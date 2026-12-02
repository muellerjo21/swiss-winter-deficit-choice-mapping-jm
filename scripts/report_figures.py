"""Figures of the results chapter (build/figures/pdf/*.pdf, vector): national ranking, drivers, language groups, map of rank 1
per region, ranks over the weather years, cost change against price change. All figures: width report.figure_width_in
(= \\linewidth), font size report.figure_font_size, no titles (the caption carries them), axis units in square
brackets, the same colour per scenario everywhere (report.scenario_colors; other scenarios grey). Data: the result
files of the pipeline and build/data/report (rule report_numbers). Runs in envs/maps.yaml."""
import sys
import tarfile
import textwrap
import tempfile
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import patheffects
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

sys.path.insert(0, str(Path(snakemake.scriptdir).parent / "src"))
from config import LANGUAGE_GROUPS, SCENARIO_DISPLAY_NAMES
from maps import load_region_geometries
from language_map import language_colors
from plot_style import ATTRIBUTE_COLORS, GRID, NEUTRAL, SERIES, TEXT_PRIMARY, TEXT_SECONDARY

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
    """Vector PDF (no timestamp: reproducible) and a PNG preview in report.preview_dir."""
    Path(OUT[key]).parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT[key], metadata={"CreationDate": None, "ModDate": None})
    preview = Path(R["preview_dir"]) / f"{p.names[key]}.png"
    preview.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(preview, dpi=R["preview_dpi"])
    plt.close(fig)


def save_slide(fig, key: str) -> None:
    """Slide version (report.slides): vector PDF next to the text figures, PNG with report.slides.dpi."""
    fig.savefig(f"{R['output']['figures']}/{p.slide_names[key]}.pdf", metadata={"CreationDate": None, "ModDate": None})
    png = Path(R["slides"]["png_dir"]) / f"{p.slide_names[key]}.png"
    png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(png, dpi=R["slides"]["dpi"])
    plt.close(fig)


def zero_line(ax, axis="x"):
    (ax.axvline if axis == "x" else ax.axhline)(0, color=TEXT_SECONDARY, linewidth=0.8, zorder=1)


def xgrid(ax):
    ax.grid(axis="x", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)


def overlaps(box, boxes) -> float:
    return sum(max(0, min(box[2], o[2]) - max(box[0], o[0])) * max(0, min(box[3], o[3]) - max(box[1], o[1]))
               for o in boxes)


def labelled_points(fig, ax, x: pd.Series, y: pd.Series, digits: int, y_digits: int = None, uniform: str = None,
                    lines: list = ()) -> None:
    """One marker per scenario in its colour (or `uniform` for all), labelled directly; scenarios at the same point
    (rounded to `digits`, e.g. S/CCGT (Ren. Methane) and + H2) share one marker split in their two colours and one
    label. Labels go to the free position (greedy, 8 directions x 3 distances) that overlaps least with other labels,
    markers and the line segments `lines` ((x0, y0, x1, y1) in data coordinates, e.g. HDI lines)."""
    y_digits = digits if y_digits is None else y_digits
    points = pd.DataFrame({"x": x, "y": y}).groupby([x.round(digits), y.round(y_digits)], sort=False)
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    marker_boxes, items = [], []
    for _, members in points:
        ids = list(members.index)
        px_, py_ = members["x"].mean(), members["y"].mean()
        style = dict(markersize=6, markeredgecolor="white", markeredgewidth=0.8, zorder=4)
        if uniform is not None:
            ax.plot(px_, py_, "o", color=uniform, **style)
        elif len({color(s) for s in ids}) == 1:
            ax.plot(px_, py_, "o", color=color(ids[0]), **style)
        else:
            ax.plot(px_, py_, "o", color=color(ids[0]), markerfacecoloralt=color(ids[1]), fillstyle="left", **style)
        p_ = ax.transData.transform((px_, py_))
        marker_boxes.append((p_[0] - 4, p_[1] - 4, p_[0] + 4, p_[1] + 4))
        names = [name(ids[0])] + [name(s).replace(name(ids[0]), "").strip() or name(s) for s in ids[1:]]
        label = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
        items.append((px_, py_, label))
    for x0, y0, x1, y1 in lines:                     # line segments as obstacles: boxes along the segment
        for f_ in np.linspace(0, 1, 12):
            q = ax.transData.transform((x0 + f_ * (x1 - x0), y0 + f_ * (y1 - y0)))
            marker_boxes.append((q[0] - 3, q[1] - 3, q[0] + 3, q[1] + 3))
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
# National ranking: mean utility and HDI per scenario, all scenarios alike; tie groups as alternating bands, labelled
# with their number at the right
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
    ax.text(1.01, (min(rows) + max(rows)) / 2, f"Group {g}", transform=ax.get_yaxis_transform(), ha="left",
            va="center", fontsize=R["figure_font_size"] - 1.5, color=TEXT_SECONDARY)
for i, (s, r) in enumerate(nat.iterrows()):
    ax.plot([r[low], r[high]], [i, i], color=TEXT_SECONDARY, linewidth=2, solid_capstyle="round", zorder=2)
    ax.plot(r["utility_national"], i, "o", color=TEXT_PRIMARY, markersize=5.5, markeredgecolor="white",
            markeredgewidth=0.8, zorder=3)
ax.set_yticks(y, [f"{int(r['rank_national'])}  {name(s)}" for s, r in nat.iterrows()])
ax.invert_yaxis()
ax.set_xlabel(f"Utility, posterior mean and {CI} [{DASH}]")
ax.tick_params(axis="y", length=0)
ax.spines["left"].set_visible(False)
xgrid(ax)
save(fig, "national_utility")

# ---------------------------------------------------------------------------------------------------------------------
# National ranking as choice shares among all scenarios at once (multinomial logit per draw and region, population-
# weighted): mean and HDI, sorted by share, dashed line at the equal share 1/n; tie groups of the utility ranking as
# alternating bands (rows of a group: from its first to its last scenario in the share order)
# ---------------------------------------------------------------------------------------------------------------------
cs_ = pd.read_csv(DATA["choice_shares"])
SHARE_LABEL = f"Choice share among all scenarios, mean and {CI} [%]"


def shares_of(group: str) -> pd.DataFrame:
    return cs_[cs_["group"] == group].set_index("scenario_id")


def equal_share_line(ax) -> None:
    ax.axvline(100 / cs_["n_scenarios"].iloc[0], color=TEXT_SECONDARY, linewidth=0.8, linestyle=(0, (4, 3)), zorder=1)


csn = shares_of("national").sort_values("share_mean", ascending=False)
share_order = list(csn.index)
fig, ax = plt.subplots(figsize=(W, 3.4), layout="constrained")
for g, members in t_main.groupby("tie_group"):
    rows = [share_order.index(s) for s in members.index]
    if g % 2 == 0:
        ax.axhspan(min(rows) - 0.5, max(rows) + 0.5, color=GRID, alpha=0.6, linewidth=0, zorder=0)
    ax.text(1.01, (min(rows) + max(rows)) / 2, f"Group {g}", transform=ax.get_yaxis_transform(), ha="left",
            va="center", fontsize=R["figure_font_size"] - 1.5, color=TEXT_SECONDARY)
for i, (s, r) in enumerate(csn.iterrows()):
    ax.plot([100 * r["share_low"], 100 * r["share_high"]], [i, i], color=TEXT_SECONDARY, linewidth=2,
            solid_capstyle="round", zorder=2)
    ax.plot(100 * r["share_mean"], i, "o", color=TEXT_PRIMARY, markersize=5.5, markeredgecolor="white",
            markeredgewidth=0.8, zorder=3)
equal_share_line(ax)
ax.set_yticks(np.arange(len(csn)), [f"{int(rk.loc[s, 'rank_national'])}  {name(s)}" for s in share_order])
ax.invert_yaxis()
ax.set_xlabel(SHARE_LABEL)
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
# Language groups (panels one below the other): (a) utility per scenario in DE-CH and FR-CH, (b) coefficients of DE-CH
# and FR-CH per attribute,
# both with HDI; * = attribute whose difference DE-CH - FR-CH has an HDI without 0. Group colours as in the language
# map (maps.languages.group_language)
# ---------------------------------------------------------------------------------------------------------------------
coef = pd.read_csv(DATA["coefficients"])
de, fr = LANGUAGE_GROUPS
group_color = {g: language_colors(p.languages)[lang] for g, lang in p.languages["group_language"].items()}
offset = {de: -0.17, fr: 0.17}
sep = R["language_separate_attributes"]       # attributes with their own small panel (own x axis), e.g. land use
attrs = [a for a in coef.loc[coef["group"] == "difference", "attribute"] if a not in sep]
clear = set(coef.loc[(coef["group"] == "difference") & coef["excludes_zero"], "attribute"])
rows_s = np.arange(len(sep)) + (len(attrs) - len(sep)) / 2      # centred, same row height as panel (b)


def stripes(ax, rows) -> None:
    """Background stripe over the full row of every second scenario/attribute (report.stripe_color, from the first),
    so that the DE-CH and FR-CH marks of one row read together; y limits exactly at the outer rows."""
    for k, row in enumerate(rows):
        if k % 2 == 0:
            ax.axhspan(row - 0.5, row + 0.5, color=R["stripe_color"], linewidth=0, zorder=0)


def shares_panel(ax, striped: bool) -> None:
    """Choice shares among all scenarios per language group, order of the national shares."""
    if striped:
        stripes(ax, range(len(share_order)))
    for i, s in enumerate(share_order):
        for g in LANGUAGE_GROUPS:
            r = shares_of(g).loc[s]
            ax.plot([100 * r["share_low"], 100 * r["share_high"]], [i + offset[g]] * 2, color=group_color[g],
                    linewidth=1.2, zorder=2)
            ax.plot(100 * r["share_mean"], i + offset[g], "o", color=group_color[g], markersize=4.5,
                    markeredgecolor="white", markeredgewidth=0.6, zorder=3)
    equal_share_line(ax)
    ax.set_yticks(np.arange(len(share_order)), [name(s) for s in share_order])
    if striped:
        ax.set_ylim(len(share_order) - 0.5, -0.5)
    else:
        ax.invert_yaxis()
    ax.set_xlabel(SHARE_LABEL)
    ax.tick_params(axis="y", length=0)
    ax.spines["left"].set_visible(False)
    xgrid(ax)


def group_legend(fig) -> None:
    fig.legend(handles=[Line2D([], [], marker="o", color=group_color[g], markeredgecolor="white", markersize=5,
                               label=g) for g in LANGUAGE_GROUPS], loc="outside upper center", ncol=2,
               handletextpad=0.3, columnspacing=1.5)


def language_figure(striped: bool):
    """(a) choice shares, (b) coefficients with the land panel; striped: background stripes in both panels."""
    fig = plt.figure(figsize=(W, 7.4), layout="constrained")
    panels = fig.subplot_mosaic([["a", "a"], ["b", "sep"]], gridspec_kw={
        "height_ratios": [len(nat), len(coef["attribute"].unique()) - len(sep)], "width_ratios": [4, 1]})
    ax_a, ax_b, ax_s = panels["a"], panels["b"], panels["sep"]
    shares_panel(ax_a, striped)
    ax_a.text(-0.02, 1.01, "(a)", transform=ax_a.transAxes, ha="right", va="bottom", fontweight="bold")
    if striped:
        stripes(ax_b, range(len(attrs)))
        stripes(ax_s, rows_s)
    for i, a in enumerate(attrs):
        for g in LANGUAGE_GROUPS:
            r = coef[(coef["attribute"] == a) & (coef["group"] == g)].iloc[0]
            ax_b.plot([r["low"], r["high"]], [i + offset[g]] * 2, color=group_color[g], linewidth=1.2, zorder=2)
            ax_b.plot(r["mean"], i + offset[g], "o", color=group_color[g], markersize=4.5, markeredgecolor="white",
                      markeredgewidth=0.6, zorder=3)
    zero_line(ax_b)
    ax_b.set_yticks(np.arange(len(attrs)), [R["attribute_names"][a] + (" *" if a in clear else "") for a in attrs])
    if striped:
        ax_b.set_ylim(len(attrs) - 0.5, -0.5)
    else:
        ax_b.invert_yaxis()
    ax_b.set_xlabel("Coefficient [utility per unit of attribute]")
    ax_b.tick_params(axis="y", length=0)
    ax_b.spines["left"].set_visible(False)
    xgrid(ax_b)
    ax_b.text(-0.02, 1.01, "(b)", transform=ax_b.transAxes, ha="right", va="bottom", fontweight="bold")
    for i, a in zip(rows_s, sep):
        for g in LANGUAGE_GROUPS:
            r = coef[(coef["attribute"] == a) & (coef["group"] == g)].iloc[0]
            ax_s.plot([r["low"], r["high"]], [i + offset[g]] * 2, color=group_color[g], linewidth=1.2, zorder=2)
            ax_s.plot(r["mean"], i + offset[g], "o", color=group_color[g], markersize=4.5, markeredgecolor="white",
                      markeredgewidth=0.6, zorder=3)
    zero_line(ax_s)
    ax_s.set_ylim(ax_b.get_ylim())
    ax_s.set_yticks(rows_s, [R["attribute_names"][a] + (" *" if a in clear else "") for a in sep])
    ax_s.tick_params(axis="y", length=0)
    ax_s.spines["left"].set_visible(False)
    # narrow panel: label on three lines, so that it is not cut at the right edge
    ax_s.set_xlabel("\n".join(textwrap.wrap(R["language_separate_label"], 16)))
    xgrid(ax_s)
    group_legend(fig)
    return fig


save(language_figure(striped=False), "languages")
save(language_figure(striped=True), "languages_striped")

# Slide: panel (a) alone, striped, wide (report.slides.aspect)
fig, ax = plt.subplots(figsize=(W, W / R["slides"]["aspect"]), layout="constrained")
shares_panel(ax, striped=True)
group_legend(fig)
save_slide(fig, "language_shares")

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
# Weather years: rank in Switzerland per weather year; scenarios with a run in the main year only as a single point
# ---------------------------------------------------------------------------------------------------------------------
wr = pd.read_csv(DATA["weather_ranks"]).set_index("scenario_id")
wr.columns = [int(c) for c in wr.columns]
years = list(p.weather_years)
only_main = [s for s in rk.index if s not in wr.index]          # scenarios with a run in the main year only
n_ranks = len(rk)
fig, ax = plt.subplots(figsize=(W, 3.7), layout="constrained")
for s in only_main:
    rank = rk.loc[s, "rank_national"]
    ax.plot(p.weather_year, rank, "o", color=color(s), markersize=4.5, markeredgecolor="white", markeredgewidth=0.6,
            zorder=3)
    ax.text(p.weather_year - 0.08, rank, name(s), ha="right", va="center", fontsize=R["figure_font_size"] - 1)
for s, r in wr.sort_values(years[0]).iterrows():
    highlighted = s in R["scenario_colors"]
    ax.plot(years, r[years], color=color(s), linewidth=2 if highlighted else 1.2, marker="o", markersize=4.5,
            markeredgecolor="white", markeredgewidth=0.6, zorder=3 if highlighted else 2)
    ax.text(years[0] - 0.08, r[years[0]], name(s), ha="right", va="center", fontsize=R["figure_font_size"] - 1)
    ax.text(years[-1] + 0.08, r[years[-1]], name(s), ha="left", va="center", fontsize=R["figure_font_size"] - 1)
ax.set_xticks(years, [str(y) for y in years])
ax.set_yticks(range(1, n_ranks + 1))
ax.set_ylim(n_ranks + 0.5, 0.5)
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
hdi_lines = []
for s, r in lg.iterrows():
    if s != R["logit_base_scenario"]:
        ax_b.plot([r["du_low"], r["du_high"]], [100 * r["p_mean"]] * 2, color=TEXT_SECONDARY, linewidth=1.6, zorder=2,
                  solid_capstyle="round")
        hdi_lines.append((r["du_low"], 100 * r["p_mean"], r["du_high"], 100 * r["p_mean"]))
curve_segments = [(a, 100 * logistic(a), c, 100 * logistic(c)) for a, c in zip(d[:-1:20], d[20::20])]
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
labelled_points(fig, ax_b, pts["du_mean"], 100 * pts["p_mean"], digits=2, y_digits=0,   # near points share a label
                uniform=TEXT_PRIMARY, lines=hdi_lines + curve_segments + [
                    (lo_ - pad, 50, hi_ + pad, 50), (0, ax_b.get_ylim()[0], 0, ax_b.get_ylim()[1])])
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

# ---------------------------------------------------------------------------------------------------------------------
# Language map: (a) share of French as main language per district (BFS structural survey, maps.district_languages),
# where Italian is the largest of the three languages the share of Italian; cantons without districts as a whole;
# (b) coefficient group of every Calliope region, Ticino hatched. Thin boundaries only.
# ---------------------------------------------------------------------------------------------------------------------
from config import CANTON_LANGUAGE, CANTON_NUMBER_TO_CODE
import geopandas as gpd
import shapely

dl = p.districts
shares = pd.read_csv(snakemake.input.district_shares)
for lang in ("de", "fr", "it"):
    shares[f"share_{lang}"] = shares[f"share_{lang}"].fillna(0.0)      # "X": not published (4 or fewer observations)
gpkg = f"/vsizip/{snakemake.input.boundaries}/{b['member']}"
districts = gpd.read_file(gpkg, layer=dl["district_layer"], columns=["name", "kantonsnummer", "icc"])
districts = districts[districts["icc"] == "CH"].to_crs(p.crs)
districts["canton"] = districts["kantonsnummer"].map(CANTON_NUMBER_TO_CODE)
districts["key"] = districts["name"].str.strip()
for article in dl["geometry_articles"]:
    districts["key"] = districts["key"].str.removeprefix(article)
cantons_geo = gpd.read_file(gpkg, layer=b["layer"], columns=["kantonsnummer"]).to_crs(p.crs)
cantons_geo["canton"] = cantons_geo["kantonsnummer"].map(CANTON_NUMBER_TO_CODE)
cantons_geo = cantons_geo.dissolve(by="canton").reset_index()
part_d = districts.merge(shares[shares["kind"] == "district"], on=["canton", "key"], how="outer", indicator=True)
if (part_d["_merge"] != "both").any():
    raise ValueError(f"districts not matched between table and geometry: "
                     f"{part_d.loc[part_d['_merge'] != 'both', ['canton', 'key', '_merge']].values.tolist()}")
part_c = cantons_geo.merge(shares[shares["kind"] == "canton"], on="canton", how="inner")
units = gpd.GeoDataFrame(pd.concat([part_d.drop(columns="_merge"), part_c], ignore_index=True), crs=p.crs)
units["geometry"] = shapely.force_2d(units.geometry.values)
if p.tolerance > 0:
    units["geometry"] = units.geometry.simplify(p.tolerance)
lang_color = language_colors(p.languages)
lo_s, hi_s = dl["share_range"]


def ramp(color_, value):
    """White (lowest share) to the full colour (highest share)."""
    w = float(np.clip((value - lo_s) / (hi_s - lo_s), 0, 1))
    return tuple(1 - w + w * c for c in matplotlib.colors.to_rgb(color_))


italian = (units["share_it"] > units["share_fr"]) & (units["share_it"] > units["share_de"])
fills = [ramp(lang_color["it"], r["share_it"]) if it else ramp(lang_color["fr"], r["share_fr"])
         for (_, r), it in zip(units.iterrows(), italian)]
fig, (ax_a, ax_b) = plt.subplots(1, 2, figsize=(W, 3.0), layout="constrained")
units.plot(ax=ax_a, color=fills, edgecolor=GRID, linewidth=0.3)
group_color = {g: lang_color[lang] for g, lang in p.languages["group_language"].items()}
regions_geo = geo[["region", "geometry"]].copy()
regions_geo["group"] = regions_geo["region"].map(CANTON_LANGUAGE)
own = regions_geo[regions_geo["group"].notna()]
own.plot(ax=ax_b, color=own["group"].map(group_color).tolist(), edgecolor="white", linewidth=0.4)
none_ = regions_geo[regions_geo["group"].isna()]
fill_ti = group_color.get(p.ticino, NEUTRAL)
plt.rcParams["hatch.color"] = "white"
none_.plot(ax=ax_b, color=fill_ti, edgecolor="white", linewidth=0.4, hatch="////")
for ax_, letter in ((ax_a, "(a)"), (ax_b, "(b)")):
    ax_.set_axis_off()
    ax_.set_aspect("equal")
    ax_.text(0.0, 1.0, letter, transform=ax_.transAxes, ha="left", va="top", fontweight="bold")
for i, lang in enumerate(("fr", "it")):
    cax = ax_a.inset_axes([0.02 + 0.5 * i, -0.12, 0.42, 0.045])
    cmap = matplotlib.colors.ListedColormap([ramp(lang_color[lang], v) for v in np.linspace(lo_s, hi_s, 64)])
    bar = fig.colorbar(plt.cm.ScalarMappable(norm=plt.Normalize(100 * lo_s, 100 * hi_s), cmap=cmap), cax=cax,
                       orientation="horizontal")
    bar.outline.set_visible(False)
    bar.set_ticks([100 * lo_s, 50, 100 * hi_s])
    bar.set_label(f"{p.languages['names'][lang]} [% of population]", fontsize=R["figure_font_size"] - 1)
handles = [Patch(facecolor=group_color[g], edgecolor="white", label=f"{g} coefficients") for g in group_color]
handles.append(Patch(facecolor=fill_ti, edgecolor="white", hatch="////",
                     label=f"Ticino ({p.ticino} coefficients)"))
ax_b.legend(handles=handles, loc="upper left", bbox_to_anchor=(0.0, -0.02), ncol=1, borderaxespad=0,
            handlelength=1.6)
save(fig, "language_map")


# ---------------------------------------------------------------------------------------------------------------------
# Stacked drivers: per scenario (all but the reference, national rank order) one horizontal bar of the contributions of
# report.stacked_drivers.groups to U(scenario) - U(reference), negative to the left and positive to the right of zero,
# diamond = total difference; colours of drivers_2016_build (ATTRIBUTE_COLORS). (a) Switzerland, then one panel per
# language group in the version _lang
# ---------------------------------------------------------------------------------------------------------------------
ds = pd.read_csv(DATA["drivers_stacked"])
stack_groups = R["stacked_drivers"]["groups"]
stack_color = {g["label"]: ATTRIBUTE_COLORS[g["color"]] if isinstance(g["color"], int) else g["color"]
               for g in stack_groups}
stack_order = [s for s in nat.index if s != REF]


def stacked_panel(ax, group: str) -> None:
    d = ds[ds["group"] == group].set_index("scenario_id").loc[stack_order]
    y = np.arange(len(d))
    pos, neg = np.zeros(len(d)), np.zeros(len(d))
    for label, c in stack_color.items():
        v = d[label].to_numpy()
        ax.barh(y, v, left=np.where(v >= 0, pos, neg), height=0.7, color=c, edgecolor="white", linewidth=0.5,
                label=label, zorder=2)
        pos, neg = pos + np.clip(v, 0, None), neg + np.clip(v, None, 0)
    ax.plot(d["total"], y, "D", color=TEXT_PRIMARY, markersize=4.5, markeredgecolor="white", markeredgewidth=0.6,
            label="Total difference", zorder=4)
    zero_line(ax)
    xgrid(ax)
    ax.set_yticks(y, [name(s) for s in d.index])
    ax.set_ylim(len(d) - 0.5, -0.5)
    ax.tick_params(axis="y", length=0)
    ax.spines["left"].set_visible(False)


def stack_legend(ax) -> tuple:
    """Legend entries in the order of the groups, the total difference last."""
    handles, labels = ax.get_legend_handles_labels()
    order = [labels.index(label) for label in [*stack_color, "Total difference"]]
    return [handles[i] for i in order], [labels[i] for i in order]


DRIVER_LABEL = f"Contribution to the utility difference to {name(REF)} [{DASH}]"
fig, ax = plt.subplots(figsize=(W, 3.6), layout="constrained")
stacked_panel(ax, "national")
ax.set_xlabel(DRIVER_LABEL)
fig.legend(*stack_legend(ax), loc="outside upper center", ncol=5, handlelength=1.2, columnspacing=1.2)
save(fig, "drivers_stacked")

panels_ = ["national", *(g.replace("-", "_") for g in LANGUAGE_GROUPS)]
fig, axes = plt.subplots(len(panels_), 1, figsize=(W, 8.2), sharex=True, layout="constrained")
for ax, group, letter in zip(axes, panels_, "abc"):
    stacked_panel(ax, group)
    ax.text(-0.02, 1.01, f"({letter})", transform=ax.transAxes, ha="right", va="bottom", fontweight="bold")
axes[-1].set_xlabel(DRIVER_LABEL)
fig.legend(*stack_legend(axes[0]), loc="outside upper center", ncol=5, handlelength=1.2, columnspacing=1.2)
save(fig, "drivers_stacked_lang")

# ---------------------------------------------------------------------------------------------------------------------
# Map of support for the reference scenario: per region the share choosing it over the best other scenario of the
# region (fairness.csv, p_vs_best); diverging scale white at 50 %, symmetric up to the largest deviation
# ---------------------------------------------------------------------------------------------------------------------
sup = fa[fa["scenario_id"] == REF].set_index("region")["p_vs_best"]
sg_ = geo[["region", "geometry"]].assign(share=lambda g: 100 * g["region"].map(sup))
if sg_["share"].isna().any():
    raise ValueError(f"regions without support value: {sorted(sg_.loc[sg_['share'].isna(), 'region'])}")
dev = float(np.abs(sg_["share"] - 50).max())
below, above = (SERIES[i] for i in R["support_map_colors"])
cmap = matplotlib.colors.LinearSegmentedColormap.from_list("support", [below, "white", above])
norm = plt.Normalize(50 - dev, 50 + dev)


def support_map(values: bool):
    """values: the share (%, one decimal) below every region code (slide version)."""
    fig, ax = plt.subplots(figsize=(W, 4.1), layout="constrained")
    sg_.plot(ax=ax, color=[cmap(norm(v)) for v in sg_["share"]], edgecolor=NEUTRAL, linewidth=0.5)
    style = dict(ha="center", va="center", fontsize=R["figure_font_size"] - 2, color=TEXT_PRIMARY,
                 path_effects=[patheffects.withStroke(linewidth=2, foreground="white")])
    for _, r in sg_.iterrows():
        pt = r.geometry.representative_point()
        if not values:
            ax.text(pt.x, pt.y, r["region"].replace("_", "/"), **style)
            continue
        ax.annotate(r["region"].replace("_", "/"), (pt.x, pt.y), xytext=(0, 3.5), textcoords="offset points", **style)
        ax.annotate(f"{r['share']:.1f}", (pt.x, pt.y), xytext=(0, -3.5), textcoords="offset points", **style)
    ax.set_axis_off()
    ax.set_aspect("equal")
    bar = fig.colorbar(plt.cm.ScalarMappable(norm=norm, cmap=cmap), ax=ax, orientation="horizontal", fraction=0.05,
                       pad=0.02, aspect=40, shrink=0.7)
    bar.outline.set_visible(False)
    bar.set_label(f"Share choosing {name(REF)} over the best other scenario of the region [%]")
    return fig


save(support_map(values=False), "support_map")
save_slide(support_map(values=True), "support_map")

# ---------------------------------------------------------------------------------------------------------------------
# Slide: stacked contributions of all scenarios incl. the reference, Switzerland, centred as drivers_2016_build: each
# segment = contribution of the group minus its mean over all scenarios, diamond = utility minus the mean utility.
# From drivers_stacked.csv (differences to the reference, which has 0): d - mean(d) = c - mean(c).
# ---------------------------------------------------------------------------------------------------------------------
d_all = ds[ds["group"] == "national"].set_index("scenario_id")[[*stack_color, "total"]]
d_all.loc[REF] = 0.0
d_all = (d_all - d_all.mean()).loc[list(nat.index)]
fig, ax = plt.subplots(figsize=(W, 3.9), layout="constrained")
y = np.arange(len(d_all))
pos, neg = np.zeros(len(d_all)), np.zeros(len(d_all))
for label, c in stack_color.items():
    v = d_all[label].to_numpy()
    ax.barh(y, v, left=np.where(v >= 0, pos, neg), height=0.7, color=c, edgecolor="white", linewidth=0.5, label=label,
            zorder=2)
    pos, neg = pos + np.clip(v, 0, None), neg + np.clip(v, None, 0)
ax.plot(d_all["total"], y, "D", color=TEXT_PRIMARY, markersize=4.5, markeredgecolor="white", markeredgewidth=0.6,
        label="Utility minus mean", zorder=4)
zero_line(ax)
xgrid(ax)
ax.set_yticks(y, [name(s) for s in d_all.index])
ax.set_ylim(len(d_all) - 0.5, -0.5)
ax.tick_params(axis="y", length=0)
ax.spines["left"].set_visible(False)
ax.set_xlabel(f"Contribution minus its mean over all scenarios [{DASH}]")
handles, labels = ax.get_legend_handles_labels()
order = [labels.index(label) for label in [*stack_color, "Utility minus mean"]]
fig.legend([handles[i] for i in order], [labels[i] for i in order], loc="outside upper center", ncol=5,
           handlelength=1.2, columnspacing=1.2)
save_slide(fig, "drivers_all")
