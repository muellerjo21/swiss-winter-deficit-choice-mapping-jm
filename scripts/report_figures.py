"""Figures of the results chapter (build/figures/pdf/*.pdf, vector): national ranking, drivers, language groups, map of rank 1
per region, ranks over the weather years, cost change against price change. All figures: width report.figure_width_in
(= \\linewidth), font size report.figure_font_size, no titles (the caption carries them), axis units in square
brackets, the same colour per scenario everywhere (report.scenario_colors; other scenarios grey). Data: the result
files of the pipeline and build/data/report (rule report_numbers). Runs in envs/maps.yaml."""
import sys
import tarfile
import tempfile
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import patheffects
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

sys.path.insert(0, str(Path(snakemake.scriptdir).parent / "src"))
from config import LANGUAGE_GROUPS, SCENARIO_DISPLAY_NAMES
from maps import load_region_geometries
from plot_style import GRID, NEUTRAL, SERIES, TEXT_PRIMARY, TEXT_SECONDARY

p = snakemake.params
R = p.report
W = R["figure_width_in"]
DATA = {Path(f).stem: f for f in snakemake.input.data}
OUT = {key: f"{p.report['output']['figures']}/{name}.pdf" for key, name in p.names.items()}
CI = f"{100 * p.credible_interval:g} % {'HDI' if p.interval_type == 'hdi' else 'interval'}"
REF = R["reference_scenario"]
DASH = "–"   # unit of dimensionless quantities

# Font: the Linux Libertine files of report.font, registered in Matplotlib for this run only (text, numbers and
# mathtext); TrueType, embedded in the PDF as vector font (pdf.fonttype 42)
from matplotlib import font_manager
FONT_DIR = Path(tempfile.mkdtemp(prefix="report_font_"))
with tarfile.open(snakemake.input.font) as archive:
    for key in ("regular", "italic", "bold", "bold_italic"):
        member = next(m for m in archive.getmembers() if Path(m.name).name == R["font"][key])
        (FONT_DIR / R["font"][key]).write_bytes(archive.extractfile(member).read())
        font_manager.fontManager.addfont(str(FONT_DIR / R["font"][key]))
FONT = font_manager.FontProperties(fname=str(FONT_DIR / R["font"]["regular"])).get_name()
plt.rcParams.update({
    "font.family": FONT, "mathtext.fontset": "custom", "mathtext.rm": FONT, "mathtext.it": f"{FONT}:italic",
    "mathtext.bf": f"{FONT}:bold", "mathtext.sf": FONT, "mathtext.tt": FONT, "mathtext.cal": FONT,
    "axes.unicode_minus": True, "font.size": R["figure_font_size"], "axes.labelsize": R["figure_font_size"],
    "axes.titlesize": R["figure_font_size"], "xtick.labelsize": R["figure_font_size"] - 1,
    "ytick.labelsize": R["figure_font_size"] - 1, "legend.fontsize": R["figure_font_size"] - 1,
    "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": TEXT_SECONDARY,
    "xtick.color": TEXT_SECONDARY, "ytick.color": TEXT_SECONDARY, "axes.labelcolor": TEXT_PRIMARY,
    "text.color": TEXT_PRIMARY, "pdf.fonttype": 42, "savefig.bbox": None, "legend.frameon": False,
})


def color(scenario: str) -> str:
    i = R["scenario_colors"].get(scenario)
    return NEUTRAL if i is None else SERIES[i]


def name(scenario: str) -> str:
    return SCENARIO_DISPLAY_NAMES[scenario]


def save(fig, key: str) -> None:
    Path(OUT[key]).parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT[key], metadata={"CreationDate": None, "ModDate": None})   # no timestamp: reproducible file
    plt.close(fig)


def zero_line(ax, axis="x"):
    (ax.axvline if axis == "x" else ax.axhline)(0, color=TEXT_SECONDARY, linewidth=0.8, zorder=1)


def xgrid(ax):
    ax.grid(axis="x", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)


def overlaps(box, boxes) -> float:
    return sum(max(0, min(box[2], o[2]) - max(box[0], o[0])) * max(0, min(box[3], o[3]) - max(box[1], o[1]))
               for o in boxes)


def labelled_points(fig, ax, x: pd.Series, y: pd.Series, digits: int, y_digits: int = None) -> None:
    """One marker per scenario in its colour, labelled directly; scenarios at the same point (rounded to `digits`, e.g.
    S/CCGT (Ren. Methane) and + H2) share one marker split in their two colours and one label. Labels go to the free
    position (greedy, 8 directions x 3 distances) that overlaps least with other labels and markers."""
    y_digits = digits if y_digits is None else y_digits
    points = pd.DataFrame({"x": x, "y": y}).groupby([x.round(digits), y.round(y_digits)], sort=False)
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    marker_boxes, items = [], []
    for _, members in points:
        ids = list(members.index)
        px_, py_ = members["x"].mean(), members["y"].mean()
        style = dict(markersize=6, markeredgecolor="white", markeredgewidth=0.8, zorder=4)
        if len({color(s) for s in ids}) == 1:
            ax.plot(px_, py_, "o", color=color(ids[0]), **style)
        else:
            ax.plot(px_, py_, "o", color=color(ids[0]), markerfacecoloralt=color(ids[1]), fillstyle="left", **style)
        p_ = ax.transData.transform((px_, py_))
        marker_boxes.append((p_[0] - 4, p_[1] - 4, p_[0] + 4, p_[1] + 4))
        names = [name(ids[0])] + [name(s).replace(name(ids[0]), "").strip() or name(s) for s in ids[1:]]
        label = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
        items.append((px_, py_, label))
    axes_box = ax.get_window_extent(renderer)
    candidates = [(dx * r_, dy * r_) for r_ in (7, 14, 22)
                  for dx, dy in [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, 1), (1, -1), (-1, -1)]]
    placed = []
    for px_, py_, label in items:
        best = None
        for dx, dy in candidates:
            ha = "left" if dx > 0 else "right" if dx < 0 else "center"
            va = "bottom" if dy > 0 else "top" if dy < 0 else "center"
            t_ = ax.annotate(label, (px_, py_), xytext=(dx, dy), textcoords="offset points", ha=ha, va=va,
                             fontsize=R["figure_font_size"] - 1.5)
            bb = t_.get_window_extent(renderer)
            box = (bb.x0 - 3, bb.y0 - 2, bb.x1 + 3, bb.y1 + 2)   # small gap between labels
            outside = (bb.x0 < axes_box.x0) + (bb.x1 > axes_box.x1) + (bb.y0 < axes_box.y0) + (bb.y1 > axes_box.y1)
            cost = overlaps(box, placed + marker_boxes) + 1e5 * outside + abs(dx) + abs(dy)
            t_.remove()
            if best is None or cost < best[0]:
                best = (cost, dx, dy, ha, va, box)
        _, dx, dy, ha, va, box = best
        ax.annotate(label, (px_, py_), xytext=(dx, dy), textcoords="offset points", ha=ha, va=va,
                    fontsize=R["figure_font_size"] - 1.5, color=TEXT_PRIMARY,
                    arrowprops=dict(arrowstyle="-", color=NEUTRAL, linewidth=0.5, shrinkA=0, shrinkB=3)
                    if abs(dx) + abs(dy) > 7 else None)
        placed.append(box)


rk = pd.read_csv(snakemake.input.rankings).set_index("scenario_id")
ties = pd.read_csv(DATA["tie_groups"])

# ---------------------------------------------------------------------------------------------------------------------
# National ranking: mean utility and HDI per scenario, tie groups as alternating bands
# ---------------------------------------------------------------------------------------------------------------------
nat = rk.sort_values("rank_national")
low = [c for c in rk.columns if c.startswith("utility_national_") and c.endswith("_low")][0]
high = low.replace("_low", "_high")
t_main = ties[(ties["weather_year"] == p.weather_year) & (ties["group"] == "national")].set_index("scenario_id")
fig, ax = plt.subplots(figsize=(W, 3.4), layout="constrained")
y = np.arange(len(nat))
for g, members in t_main.groupby("tie_group"):
    rows = [list(nat.index).index(s) for s in members.index]
    if g % 2 == 0:
        ax.axhspan(min(rows) - 0.5, max(rows) + 0.5, color=GRID, alpha=0.6, linewidth=0, zorder=0)
for i, (s, r) in enumerate(nat.iterrows()):
    ax.plot([r[low], r[high]], [i, i], color=color(s), linewidth=2, solid_capstyle="round", zorder=2)
    ax.plot(r["utility_national"], i, "o", color=color(s), markersize=5.5, markeredgecolor="white",
            markeredgewidth=0.8, zorder=3)
ax.set_yticks(y, [f"{int(r['rank_national'])}  {name(s)}" for s, r in nat.iterrows()])
ax.invert_yaxis()
ax.set_xlabel(f"Utility, posterior mean and {CI} [{DASH}]")
ax.tick_params(axis="y", length=0)
ax.spines["left"].set_visible(False)
xgrid(ax)
save(fig, "national")

# ---------------------------------------------------------------------------------------------------------------------
# Drivers: contribution of every attribute group to U(scenario) - U(reference), one panel per scenario
# ---------------------------------------------------------------------------------------------------------------------
drv = pd.read_csv(DATA["drivers"]).set_index("scenario_id")
groups = [c for c in drv.columns if c != "total"]
short = {g: g.split(" (")[0] for g in groups}
short.update({"Cost": "Price", "Import": "Imports"})
labels = [short[g] for g in groups] + ["Total"]
fig, axes = plt.subplots(1, len(drv), figsize=(W, 2.9), sharey=True, sharex=True, layout="constrained")
for ax, (s, r) in zip(axes, drv.iterrows()):
    values = [r[g] for g in groups] + [r["total"]]
    colors = [color(s)] * len(groups) + [TEXT_PRIMARY]
    ax.barh(np.arange(len(values)), values, color=colors, height=0.7, edgecolor="white", linewidth=0.5, zorder=2)
    zero_line(ax)
    xgrid(ax)
    ax.set_title(name(s).replace(" (", "\n("), fontsize=R["figure_font_size"] - 1, loc="left")
    ax.tick_params(axis="y", length=0)
    ax.spines["left"].set_visible(False)
axes[0].set_yticks(np.arange(len(labels)), labels)
axes[0].invert_yaxis()
fig.supxlabel(f"Contribution to the utility difference to {name(REF)} [{DASH}]", fontsize=R["figure_font_size"])
save(fig, "drivers")

# ---------------------------------------------------------------------------------------------------------------------
# Language groups: (a) utility per scenario in DE-CH and FR-CH, (b) difference of the coefficients DE-CH - FR-CH
# ---------------------------------------------------------------------------------------------------------------------
coef = pd.read_csv(DATA["coefficients"])
de, fr = LANGUAGE_GROUPS
marker = {de: dict(marker="o", markerfacecolor=TEXT_PRIMARY, markeredgecolor=TEXT_PRIMARY),
          fr: dict(marker="o", markerfacecolor="white", markeredgecolor=TEXT_PRIMARY)}
offset = {de: -0.17, fr: 0.17}
fig, (ax_a, ax_b) = plt.subplots(1, 2, figsize=(W, 3.6), layout="constrained", gridspec_kw={"width_ratios": [1.15, 1]})
for i, s in enumerate(nat.index):
    for g in LANGUAGE_GROUPS:
        tag = g.replace("-", "_")
        lo, hi = [c for c in rk.columns if c.startswith(f"utility_{tag}_") and c.endswith("_low")][0], None
        hi = lo.replace("_low", "_high")
        ax_a.plot([rk.loc[s, lo], rk.loc[s, hi]], [i + offset[g]] * 2, color=TEXT_SECONDARY, linewidth=1.1, zorder=2)
        ax_a.plot(rk.loc[s, f"utility_{tag}"], i + offset[g], markersize=4.5, linestyle="none", zorder=3, **marker[g])
ax_a.set_yticks(np.arange(len(nat)), [name(s) for s in nat.index])
ax_a.invert_yaxis()
ax_a.set_xlabel(f"Utility, mean and {CI}\n[{DASH}]")
ax_a.tick_params(axis="y", length=0)
ax_a.spines["left"].set_visible(False)
xgrid(ax_a)
ax_a.text(-0.02, 1.01, "(a)", transform=ax_a.transAxes, ha="right", va="bottom", fontweight="bold")
d = coef[coef["group"] == "difference"].reset_index(drop=True)
for i, r in d.iterrows():
    ax_b.plot([r["low"], r["high"]], [i, i], color=TEXT_PRIMARY if r["excludes_zero"] else NEUTRAL, linewidth=1.6,
              zorder=2)
    ax_b.plot(r["mean"], i, "s", markersize=4.5, zorder=3, color=TEXT_PRIMARY if r["excludes_zero"] else NEUTRAL,
              markerfacecolor=TEXT_PRIMARY if r["excludes_zero"] else "white")
zero_line(ax_b)
ax_b.set_yticks(np.arange(len(d)), [R["attribute_names"][a] for a in d["attribute"]])
ax_b.invert_yaxis()
ax_b.set_xlabel(f"Coefficient {de} − {fr}\n[utility per unit]")
ax_b.tick_params(axis="y", length=0)
ax_b.spines["left"].set_visible(False)
xgrid(ax_b)
ax_b.text(-0.02, 1.01, "(b)", transform=ax_b.transAxes, ha="right", va="bottom", fontweight="bold")
fig.legend(handles=[*(Line2D([], [], linestyle="none", markersize=4.5, label=g, **marker[g]) for g in LANGUAGE_GROUPS),
                    Line2D([], [], marker="s", color=TEXT_PRIMARY, markersize=4.5, label=f"(b) {CI} without 0"),
                    Line2D([], [], marker="s", color=NEUTRAL, markerfacecolor="white", markersize=4.5,
                           label=f"(b) {CI} with 0")], loc="outside upper center", ncol=4, handletextpad=0.3,
           columnspacing=1.2)
save(fig, "languages")

# ---------------------------------------------------------------------------------------------------------------------
# Map: scenario on rank 1 per region; hatched where its P(rank 1) is below the tie threshold
# ---------------------------------------------------------------------------------------------------------------------
b = p.boundaries
geo = load_region_geometries(snakemake.input.boundaries, b["member"], b["layer"], p.crs, p.tolerance)
reg = pd.read_csv(DATA["regions"])
geo = geo.merge(reg[["region", "scenario_id", "p_rank1", "weight"]], on="region", how="left")
if geo["scenario_id"].isna().any():
    raise ValueError(f"regions without rank 1: {sorted(geo.loc[geo['scenario_id'].isna(), 'region'])}")


def regions_text(n: int) -> str:
    return f"{n} region" if n == 1 else f"{n} regions"


fig, ax = plt.subplots(figsize=(W, 4.1), layout="constrained")
uncertain = geo["p_rank1"] < R["tie_threshold"]
geo.plot(ax=ax, color=[color(s) for s in geo["scenario_id"]], edgecolor="white", linewidth=0.8)
plt.rcParams["hatch.color"] = "white"
geo[uncertain].plot(ax=ax, facecolor="none", edgecolor="white", linewidth=0, hatch="////")
geo.boundary.plot(ax=ax, color="white", linewidth=0.8)
for _, r in geo.iterrows():
    pt = r.geometry.representative_point()
    ax.text(pt.x, pt.y, r["region"].replace("_", "/"), ha="center", va="center", fontsize=R["figure_font_size"] - 2,
            color=TEXT_PRIMARY, path_effects=[patheffects.withStroke(linewidth=2, foreground="white")])
ax.set_axis_off()
ax.set_aspect("equal")
order = reg.groupby("scenario_id")["weight"].sum().sort_values(ascending=False)
handles = [Patch(facecolor=color(s), edgecolor="white",
                 label=f"{name(s)}: {regions_text((reg['scenario_id'] == s).sum())}, {100 * w:.1f} %")
           for s, w in order.items()]
handles.append(Patch(facecolor=NEUTRAL, edgecolor="white", hatch="////",
                     label=f"P(rank 1) below {100 * R['tie_threshold']:g} %"))
ax.legend(handles=handles, loc="upper left", bbox_to_anchor=(0, 0), ncol=2, borderaxespad=0, columnspacing=1.2,
          handlelength=1.6)
save(fig, "regions_map")

# ---------------------------------------------------------------------------------------------------------------------
# Weather years: rank of the scenarios available in all years, Switzerland
# ---------------------------------------------------------------------------------------------------------------------
wr = pd.read_csv(DATA["weather_ranks"]).set_index("scenario_id")
wr.columns = [int(c) for c in wr.columns]
years = list(p.weather_years)
fig, ax = plt.subplots(figsize=(W, 3.5), layout="constrained")
for s, r in wr.sort_values(years[0]).iterrows():
    highlighted = s in R["scenario_colors"]
    ax.plot(years, r[years], color=color(s), linewidth=2 if highlighted else 1.2, marker="o", markersize=4.5,
            markeredgecolor="white", markeredgewidth=0.6, zorder=3 if highlighted else 2)
    ax.text(years[0] - 0.08, r[years[0]], name(s), ha="right", va="center", fontsize=R["figure_font_size"] - 1)
    ax.text(years[-1] + 0.08, r[years[-1]], name(s), ha="left", va="center", fontsize=R["figure_font_size"] - 1)
ax.set_xticks(years, [str(y) for y in years])
ax.set_yticks(range(1, len(wr) + 1))
ax.set_ylim(len(wr) + 0.5, 0.5)
ax.set_xlim(years[0] - 2.4, years[-1] + 2.4)
ax.set_ylabel(f"Rank in Switzerland [{DASH}]")
ax.set_xlabel("Weather year")
ax.spines["bottom"].set_bounds(years[0], years[-1])
ax.spines["left"].set_visible(False)
ax.tick_params(axis="y", length=0)
ax.grid(axis="x", color=GRID, linewidth=0.6)
save(fig, "weather_years")

# ---------------------------------------------------------------------------------------------------------------------
# Cost change (computed from the result files) against price change, all scenarios, labelled directly
# ---------------------------------------------------------------------------------------------------------------------
cp = pd.read_csv(DATA["cost_price"]).set_index("scenario_id")
fig, ax = plt.subplots(figsize=(W, 3.6), layout="constrained")
fit = np.polyfit(cp["cost_change_pct"], cp["price_change_pct"], 1)
xs = np.array([cp["cost_change_pct"].min(), cp["cost_change_pct"].max()])
ax.plot(xs, np.polyval(fit, xs), color=NEUTRAL, linewidth=0.8, linestyle=(0, (4, 3)), zorder=1)
zero_line(ax, "x")
zero_line(ax, "y")
ax.set_xlim(cp["cost_change_pct"].min() - 6, cp["cost_change_pct"].max() + 6)
ax.set_ylim(cp["price_change_pct"].min() - 3, cp["price_change_pct"].max() + 3)
ax.set_xlabel("System cost change vs. EP2050+ [%]")
ax.set_ylabel("Price change vs. today [%]")
labelled_points(fig, ax, cp["cost_change_pct"], cp["price_change_pct"], digits=1)
ax.grid(color=GRID, linewidth=0.6)
ax.set_axisbelow(True)
save(fig, "cost_price")

# ---------------------------------------------------------------------------------------------------------------------
# Utility and choice probability: (a) logistic curve P = 1 / (1 + exp(-dU)) with the range of the scenarios,
# (b) zoom on that range, every scenario at its utility difference to the base scenario (mean and HDI) and its share
# chosen over the base scenario
# ---------------------------------------------------------------------------------------------------------------------
lg = pd.read_csv(DATA["utility_logit"]).set_index("scenario_id")
base = name(R["logit_base_scenario"])
logistic = lambda d: 1 / (1 + np.exp(-d))   # noqa: E731
fig, (ax_a, ax_b) = plt.subplots(1, 2, figsize=(W, 3.6), layout="constrained", gridspec_kw={"width_ratios": [1, 1.7]})
lo_, hi_ = lg["du_low"].min(), lg["du_high"].max()
pad = 0.1 * (hi_ - lo_)
d = np.linspace(-4, 4, 400)
ax_a.plot(d, 100 * logistic(d), color=TEXT_PRIMARY, linewidth=1.4)
ax_a.axvspan(lo_ - pad, hi_ + pad, color=GRID, zorder=0)
ax_a.axhline(50, color=NEUTRAL, linewidth=0.6, linestyle=(0, (3, 2)))
ax_a.set_xlabel(f"Utility difference $\\Delta U$ [{DASH}]")
ax_a.set_ylabel(f"Probability of choosing the scenario [%]")
ax_a.set_xlim(-4, 4)
ax_a.set_ylim(0, 100)
ax_a.text(-0.02, 1.01, "(a)", transform=ax_a.transAxes, ha="right", va="bottom", fontweight="bold")
d = np.linspace(lo_ - pad, hi_ + pad, 200)
ax_b.plot(d, 100 * logistic(d), color=NEUTRAL, linewidth=1.0, zorder=1)
for s, r in lg.iterrows():
    if s != R["logit_base_scenario"]:
        ax_b.plot([r["du_low"], r["du_high"]], [100 * r["p_mean"]] * 2, color=color(s), linewidth=1.6, zorder=2,
                  solid_capstyle="round")
ax_b.set_xlim(lo_ - pad, hi_ + pad)
ax_b.set_ylim(100 * logistic(lo_ - pad), 100 * logistic(hi_ + pad))
ax_b.set_xlabel(f"Utility difference to {base} [{DASH}]")
ax_b.set_ylabel(f"Share choosing it over {base} [%]")
ax_b.grid(color=GRID, linewidth=0.6)
ax_b.set_axisbelow(True)
ax_b.text(-0.02, 1.01, "(b)", transform=ax_b.transAxes, ha="right", va="bottom", fontweight="bold")
ax_b.axvline(0, color=TEXT_SECONDARY, linewidth=0.7, zorder=1)      # the base scenario itself: dU = 0, 50 %
ax_b.axhline(50, color=TEXT_SECONDARY, linewidth=0.7, zorder=1)
pts = lg.drop(index=R["logit_base_scenario"])
labelled_points(fig, ax_b, pts["du_mean"], 100 * pts["p_mean"], digits=2, y_digits=0)   # near points share a label
save(fig, "utility_logit")

# ---------------------------------------------------------------------------------------------------------------------
# Drivers on one shared axis: contribution of every attribute group to U(scenario) - U(reference), one bar per scenario
# in its colour (order report.driver_scenarios), all scenarios on the same scale
# ---------------------------------------------------------------------------------------------------------------------
n_s = len(drv)
height = 0.8 / n_s
fig, ax = plt.subplots(figsize=(W, 4.2), layout="constrained")
for i, (s, r) in enumerate(drv.iterrows()):
    values = [r[g] for g in groups] + [r["total"]]
    ax.barh(np.arange(len(values)) - 0.4 + (i + 0.5) * height, values, height=height * 0.92, color=color(s),
            edgecolor="white", linewidth=0.3, label=name(s), zorder=2)
for k in range(len(labels)):
    ax.axhspan(k - 0.5, k + 0.5, color=GRID if k % 2 else "none", alpha=0.35, linewidth=0, zorder=0)
zero_line(ax)
xgrid(ax)
ax.set_yticks(np.arange(len(labels)), labels)
ax.set_ylim(len(labels) - 0.5, -0.5)
ax.tick_params(axis="y", length=0)
ax.spines["left"].set_visible(False)
ax.set_xlabel(f"Contribution to the utility difference to {name(REF)} [{DASH}]")
fig.legend(loc="outside upper center", ncol=3, handlelength=1.2, columnspacing=1.2)
save(fig, "drivers_shared")

# ---------------------------------------------------------------------------------------------------------------------
# Fairness: per scenario the regional shares choosing it over the best other scenario of the region; range, minimum
# (scenario colour) and the regions that host the plants of report.affected_group in the reference scenario
# ---------------------------------------------------------------------------------------------------------------------
fa = pd.read_csv(DATA["fairness"])
order_s = list(nat.index)
affected = list(fa.loc[fa["affected"], "region"].drop_duplicates())
markers = dict(zip(affected, ["^", "D", "s", "v", "P"]))
fig, ax = plt.subplots(figsize=(W, 3.9), layout="constrained")
for i, s in enumerate(order_s):
    g = fa[fa["scenario_id"] == s]
    ax.plot([100 * g["p_vs_best"].min(), 100 * g["p_vs_best"].max()], [i, i], color=GRID, linewidth=5,
            solid_capstyle="round", zorder=1)
    ax.plot(100 * g["p_vs_best"], [i] * len(g), "|", color=NEUTRAL, markersize=7, zorder=2)
    for r_, mk in markers.items():
        v = g.loc[g["region"] == r_, "p_vs_best"].iloc[0]
        ax.plot(100 * v, i, mk, color=TEXT_PRIMARY, markerfacecolor="white", markersize=4.5, markeredgewidth=0.9,
                zorder=3)
    low = g.loc[g["p_vs_best"].idxmin()]
    ax.plot(100 * low["p_vs_best"], i, "o", color=color(s), markeredgecolor="white", markersize=7, zorder=4)
ax.axvline(50, color=TEXT_SECONDARY, linewidth=0.8, zorder=1)
ax.set_yticks(np.arange(len(order_s)), [name(s) for s in order_s])
ax.invert_yaxis()
ax.tick_params(axis="y", length=0)
ax.spines["left"].set_visible(False)
ax.set_xlabel("Share choosing the scenario over the best other scenario of the region [%]")
xgrid(ax)
handles = [Line2D([], [], marker="|", linestyle="none", color=NEUTRAL, markersize=7, label="Region"),
           Line2D([], [], marker="o", linestyle="none", color=TEXT_SECONDARY, markeredgecolor="white", markersize=7,
                  label="Lowest region")]
handles += [Line2D([], [], marker=mk, linestyle="none", color=TEXT_PRIMARY, markerfacecolor="white", markersize=4.5,
                   label=R["region_names"][r_]) for r_, mk in markers.items()]
fig.legend(handles=handles, loc="outside upper center", ncol=len(handles), handletextpad=0.3, columnspacing=1.0)
save(fig, "fairness")
