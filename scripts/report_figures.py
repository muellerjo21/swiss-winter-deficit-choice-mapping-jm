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
from plot_style import (ATTRIBUTE_COLORS, CHOICE_CMAP, GRID, NEUTRAL, SCENARIO_1_COLOR, SCENARIO_2_COLOR, SERIES,
                        TEXT_PRIMARY, TEXT_SECONDARY, text_color_on)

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


SLIDE_SCALE = R["slides"]["font_scale"]


def save_slide(fig, key: str, scale: float = None) -> None:
    """Slide version (report.slides): all font sizes times scale (None: report.slides.font_scale, readable on a
    projector; the constrained layout adapts when saving), vector PDF next to the text figures, PNG with
    report.slides.dpi."""
    for text in fig.findobj(matplotlib.text.Text):
        text.set_fontsize(text.get_fontsize() * (SLIDE_SCALE if scale is None else scale))
    fig.canvas.draw()                              # x labels wider than the figure: on two lines
    renderer = fig.canvas.get_renderer()
    for ax in fig.axes:
        label = ax.xaxis.label
        box = label.get_window_extent(renderer)
        if label.get_text() and (box.x0 < 0 or box.x1 > fig.bbox.width):
            label.set_text("\n".join(textwrap.wrap(label.get_text(), len(label.get_text()) // 2 + 8)))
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
# weighted): mean and HDI, dashed line at the equal share 1/n. Rows, rank numbers and tie groups follow the national
# utility ranking (rank_national, as the tables and the text): averaging the regional shares is not linear in the
# utilities, so the order of the mean shares can differ from the utility ranks within a tie group
# ---------------------------------------------------------------------------------------------------------------------
cs_ = pd.read_csv(DATA["choice_shares"])
SHARE_LABEL = f"Choice share among all scenarios, mean and {CI} [%]"


def shares_of(group: str) -> pd.DataFrame:
    return cs_[cs_["group"] == group].set_index("scenario_id")


def equal_share_line(ax) -> None:
    ax.axvline(100 / cs_["n_scenarios"].iloc[0], color=TEXT_SECONDARY, linewidth=0.8, linestyle=(0, (4, 3)), zorder=1)


share_order = list(nat.index)
csn = shares_of("national").loc[share_order]


def national_share_figure(height: float, width: float = W, group_labels: bool = True):
    fig, ax = plt.subplots(figsize=(width, height), layout="constrained")
    for g, members in t_main.groupby("tie_group"):
        rows = [share_order.index(s) for s in members.index]
        if g % 2 == 0:
            ax.axhspan(min(rows) - 0.5, max(rows) + 0.5, color=GRID, alpha=0.6, linewidth=0, zorder=0)
        if group_labels:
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
    return fig


save(national_share_figure(3.4), "national")
save_slide(national_share_figure(W / R["slides"]["aspect"]), "national")
# wide slide (report.slides.wide): without group labels, fonts as the text version relative to the width
CM = 2.54
wide_w, wide_h = R["slides"]["wide"]["width_cm"] / CM, R["slides"]["wide"]["height_cm"] / CM
save_slide(national_share_figure(wide_h, wide_w, group_labels=False), "national_wide", scale=wide_w / W)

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

# Today (report.today_comparison, rule today_comparison): (1) utility of all scenarios and Today as the national
# ranking figure (posterior mean and HDI, order and rank labels of the import variant main_variant), Today in its
# colour, the other variant as an open marker in the same row; (2) the contributions of the driver figure for U(Today) -
# U(reference), one panel per import variant, nuclear share separately
TO = R["today_comparison"]
tu = pd.read_csv(snakemake.input.today_utilities)
v_main = TO["main_variant"]
(v_alt,) = [v for v in TO["import_variants"] if v != v_main]


def today_utility_figure(v_main: str, v_alt: str):
    """v_main: filled marker, order and rank labels; v_alt: open marker in the row of Today."""
    ua = tu[tu["variant"] == v_main].set_index("scenario_id").sort_values("rank")
    ub = tu[tu["variant"] == v_alt].set_index("scenario_id")
    fig, ax = plt.subplots(figsize=(W, 3.6), layout="constrained")
    for i, (s, r) in enumerate(ua.iterrows()):
        c = TO["color"] if s == TO["id"] else TEXT_SECONDARY
        ax.plot([r["utility_low"], r["utility_high"]], [i, i], color=c, linewidth=2, solid_capstyle="round", zorder=2)
        ax.plot(r["utility"], i, "o", color=TEXT_PRIMARY if s != TO["id"] else TO["color"], markersize=5.5,
                markeredgecolor="white", markeredgewidth=0.8, zorder=3)
        if s == TO["id"]:
            b = ub.loc[s]
            ax.plot([b["utility_low"], b["utility_high"]], [i, i], color=TO["color"], linewidth=1,
                    linestyle=(0, (2, 1.5)), zorder=2)
            ax.plot(b["utility"], i, "o", color=TO["color"], markerfacecolor="white", markersize=5.5,
                    markeredgewidth=1.2, zorder=3)
    ax.set_yticks(np.arange(len(ua)), [f"{int(r['rank'])}  {TO['name'] if s == TO['id'] else name(s)}"
                                       for s, r in ua.iterrows()])
    for tick, s in zip(ax.get_yticklabels(), ua.index):
        if s == TO["id"]:
            tick.set_color(TO["color"])
            tick.set_fontweight("bold")
    ax.invert_yaxis()
    ax.set_xlabel(f"Utility, posterior mean and {CI} [{DASH}]")
    ax.tick_params(axis="y", length=0)
    ax.spines["left"].set_visible(False)
    xgrid(ax)
    spec = TO["import_variants"]
    ax.legend(handles=[
        Line2D([], [], marker="o", color=TO["color"], markeredgecolor="white", linewidth=2,
               label=f"{TO['name']}, {v_main}: {spec[v_main]['label']}"),
        Line2D([], [], marker="o", color=TO["color"], markerfacecolor="white", linewidth=1, linestyle=(0, (2, 1.5)),
               label=f"{TO['name']}, {v_alt}: {spec[v_alt]['label']} (rank {int(ub.loc[TO['id'], 'rank'])})")],
        loc="upper left", handlelength=2.2)
    return fig


save(today_utility_figure(v_main, v_alt), f"today_utility_{v_main}")

td = pd.read_csv(snakemake.input.today_drivers).set_index("variant")
t_groups = [c for c in td.columns if c not in ("label", "reference", "total") and not c.startswith("term_")]
t_labels = [{"Cost": "Price", "Import": "Imports"}.get(g, g.split(" (")[0]) for g in t_groups] + ["Total"]
fig, axes = plt.subplots(1, len(td), figsize=(W, 2.9), sharey=True, sharex=True, layout="constrained")
for ax, (v, r) in zip(np.atleast_1d(axes), td.iterrows()):
    values = [r[g] for g in t_groups] + [r["total"]]
    ax.barh(np.arange(len(values)), values, color=[TO["color"]] * len(t_groups) + [TEXT_PRIMARY], height=0.7,
            edgecolor="white", linewidth=0.5, zorder=2)
    zero_line(ax)
    xgrid(ax)
    ax.set_title(f"{TO['name']}, {v}: {r['label']}", fontsize=R["figure_font_size"] - 1, loc="left")
    ax.tick_params(axis="y", length=0)
    ax.spines["left"].set_visible(False)
np.atleast_1d(axes)[0].set_yticks(np.arange(len(t_labels)), t_labels)
np.atleast_1d(axes)[0].invert_yaxis()
fig.supxlabel(f"Contribution to the utility difference to {name(td['reference'].iloc[0])} [{DASH}]",
              fontsize=R["figure_font_size"])
save(fig, "today_drivers")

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
    """Choice shares among all scenarios per language group, rows in the order of the national utility ranking."""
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
def weather_figure(height: float, pad: float):
    """pad: space for the names left and right of the years (in years)."""
    fig, ax = plt.subplots(figsize=(W, height), layout="constrained")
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
    ax.set_xlim(years[0] - pad, years[-1] + pad)
    ax.set_ylabel(f"Rank in Switzerland [{DASH}]")
    ax.set_xlabel("Weather year")
    ax.spines["bottom"].set_bounds(years[0], years[-1])
    ax.spines["left"].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.grid(axis="x", color=GRID, linewidth=0.6)
    return fig


save(weather_figure(3.7, 2.4), "weather_years")
save_slide(weather_figure(W / R["slides"]["aspect"], 2.4 * SLIDE_SCALE), "weather_years")   # names scale with the font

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


def support_map(values: bool, scale: float = 1.0):
    """values: the share (%, one decimal) below every region code (slide version); scale: factor of the font size
    the figure is saved with (gap between code and value)."""
    fig, ax = plt.subplots(figsize=(W, 4.1), layout="constrained")
    sg_.plot(ax=ax, color=[cmap(norm(v)) for v in sg_["share"]], edgecolor=NEUTRAL, linewidth=0.5)
    style = dict(ha="center", va="center", fontsize=R["figure_font_size"] - 2, color=TEXT_PRIMARY,
                 path_effects=[patheffects.withStroke(linewidth=2, foreground="white")])
    for _, r in sg_.iterrows():
        pt = r.geometry.representative_point()
        if not values:
            ax.text(pt.x, pt.y, r["region"].replace("_", "/"), **style)
            continue
        dx, dy = (np.array(R["support_map_label_offsets"].get(r["region"], (0, 0))) * scale).tolist()
        ax.annotate(r["region"].replace("_", "/"), (pt.x, pt.y), xytext=(dx, dy + 3.5 * scale), textcoords="offset points",
                    **style)
        ax.annotate(f"{r['share']:.1f}", (pt.x, pt.y), xytext=(dx, dy - 3.5 * scale), textcoords="offset points",
                    **style)
    ax.set_axis_off()
    ax.set_aspect("equal")
    bar = fig.colorbar(plt.cm.ScalarMappable(norm=norm, cmap=cmap), ax=ax, orientation="horizontal", fraction=0.05,
                       pad=0.02, aspect=40, shrink=0.7)
    bar.outline.set_visible(False)
    bar.set_label(f"Share choosing {name(REF)} over the best other scenario of the region [%]")
    return fig


save(support_map(values=False), "support_map")
save_slide(support_map(values=True, scale=SLIDE_SCALE), "support_map")

# ---------------------------------------------------------------------------------------------------------------------
# Slide: stacked contributions of all scenarios incl. the reference, Switzerland, centred as drivers_2016_build: each
# segment = contribution of the group minus its mean over all scenarios, diamond = utility minus the mean utility.
# From drivers_stacked.csv (differences to the reference, which has 0): d - mean(d) = c - mean(c).
# ---------------------------------------------------------------------------------------------------------------------
d_all = ds[ds["group"] == "national"].set_index("scenario_id")[[*stack_color, "total"]]
d_all.loc[REF] = 0.0
d_all = (d_all - d_all.mean()).loc[list(nat.index)]


def drivers_all_figure(d=None, colors=None, height: float = 3.9, separated: int = 0):
    """d: rows to plot (default d_all), colors: group -> colour (default stack_color), separated: number of rows at the
    bottom below a line (labelled with report.today_comparison.name instead of a scenario name)."""
    d = d_all if d is None else d
    colors = stack_color if colors is None else colors
    fig, ax = plt.subplots(figsize=(W, height), layout="constrained")
    drivers_all_panel(ax, d, colors, separated)
    ax.set_xlabel(f"Contribution minus its mean over all scenarios [{DASH}]")
    drivers_all_legend(fig, ax, colors)
    return fig


def drivers_all_panel(ax, d, colors, separated: int = 0) -> None:
    """Stacked contributions (colors: group -> colour) and diamond (total) of the rows of d, in this order."""
    y = np.arange(len(d))
    pos, neg = np.zeros(len(d)), np.zeros(len(d))
    for label, c in colors.items():
        v = d[label].to_numpy()
        ax.barh(y, v, left=np.where(v >= 0, pos, neg), height=0.7, color=c, edgecolor="white", linewidth=0.5,
                label=label, zorder=2)
        pos, neg = pos + np.clip(v, 0, None), neg + np.clip(v, None, 0)
    ax.plot(d["total"], y, "D", color=TEXT_PRIMARY, markersize=4.5, markeredgecolor="white", markeredgewidth=0.6,
            label="Utility minus mean", zorder=4)
    zero_line(ax)
    xgrid(ax)
    ax.set_yticks(y, [name(s) if s in SCENARIO_DISPLAY_NAMES else TO["name"] for s in d.index])
    if separated:
        ax.axhline(len(d) - separated - 0.5, color=TEXT_SECONDARY, linewidth=0.8, zorder=3)
    ax.set_ylim(len(d) - 0.5, -0.5)
    ax.tick_params(axis="y", length=0)
    ax.spines["left"].set_visible(False)


def drivers_all_legend(fig, ax, colors, total_label: str = "Utility minus mean") -> None:
    """Legend above the figure: the groups in their order, the diamond last."""
    handles, labels = ax.get_legend_handles_labels()
    order = [labels.index(label) for label in [*colors, total_label]]
    fig.legend([handles[i] for i in order], [labels[i] for i in order], loc="outside upper center", ncol=5,
               handlelength=1.2, columnspacing=1.2)


save_slide(drivers_all_figure(), "drivers_all")

# ---------------------------------------------------------------------------------------------------------------------
# Slide: one region (report.region_comparison), contributions of report.stacked_drivers.groups to U(first) - U(second)
# as one stacked bar (negative to the left, positive to the right), diamond = total difference; values in the segments
# that are wide enough, below the diamond. Style of drivers_stacked_all.
# ---------------------------------------------------------------------------------------------------------------------
from plot_style import text_color_on

rd = pd.read_csv(DATA["region_drivers"]).set_index("label")
first, second, region_ = rd["first"].iloc[0], rd["second"].iloc[0], rd["region"].iloc[0]
fig, ax = plt.subplots(figsize=(W, W / R["slides"]["aspect"] * 0.6), layout="constrained")
pos = neg = 0.0
span = rd.loc[list(stack_color), "difference"].abs().sum()
for label, c in stack_color.items():
    v = rd.loc[label, "difference"]
    left = pos if v >= 0 else neg
    ax.barh(0, v, left=left, height=0.6, color=c, edgecolor="white", linewidth=0.5, label=label, zorder=2)
    if abs(v) >= 0.06 * SLIDE_SCALE * span:        # wide enough for the value at the font size of the slide
        ax.text(left + v / 2, -0.15, f"{v:+.3f}".replace("-", "−"), ha="center", va="center", fontsize=R["figure_font_size"] - 1,
                color=text_color_on(matplotlib.colors.to_rgba(c)), zorder=3)
    pos, neg = (pos + v, neg) if v >= 0 else (pos, neg + v)
ax.plot(rd.loc["total", "difference"], 0, "D", color=TEXT_PRIMARY, markersize=6, markeredgecolor="white",
        markeredgewidth=0.8, label="Total difference", zorder=4)
zero_line(ax)
xgrid(ax)
ax.set_yticks([0], [f"{name(first)} −\n{name(second)}"])
ax.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(5))
ax.set_ylim(-0.6, 0.6)
ax.tick_params(axis="y", length=0)
ax.spines["left"].set_visible(False)
ax.set_xlabel(f"Contribution to the utility difference in {R['region_names'][region_]} [{DASH}]")
handles, labels_ = ax.get_legend_handles_labels()
order = [labels_.index(label) for label in [*stack_color, "Total difference"]]
fig.legend([handles[i] for i in order], [labels_[i] for i in order], loc="outside upper center", ncol=5,
           handlelength=1.2, columnspacing=1.2)
save_slide(fig, "region_drivers")

# ---------------------------------------------------------------------------------------------------------------------
# Report versions of slide figures (fonts and width of the text figures, no slide scaling):
# - choice_shares_report: choice shares as national_ranking_<year>_slide_wide (tie groups as bands, without labels)
# - pairwise_report: P(row chosen over column) of all pairs in %, rows and columns in national rank order, as
#   pairwise_national_<year>_slide (full matrix, grey diagonal, colour bar right)
# - drivers_all_report: as drivers_stacked_all_<year>_slide
# - language_shares_report: (a) choice shares DE-CH and FR-CH as language_shares_<year>_slide, (b) difference of the
#   coefficients DE-CH - FR-CH with HDI, filled marker = HDI without 0; language_separate_attributes in their own panel
# - support_map_report: as <reference>_support_map_<year>_slide, share in every region
# ---------------------------------------------------------------------------------------------------------------------
save(national_share_figure(3.4, group_labels=False), "choice_shares_report")

pm = pd.read_csv(snakemake.input.pairwise_matrix)
rank_order = list(nat.index)
pm_grid = (pm.pivot(index="scenario_1", columns="scenario_2", values="p_mean").loc[rank_order, rank_order] * 100)
pm_grid = pm_grid.where(~np.eye(len(rank_order), dtype=bool))          # diagonal without value
fig, ax = plt.subplots(figsize=(W, 4.6), layout="constrained")
ax.imshow(np.where(np.eye(len(rank_order), dtype=bool), 1.0, np.nan),
          cmap=matplotlib.colors.ListedColormap([GRID]), aspect="auto")
image = ax.imshow(np.ma.masked_invalid(pm_grid.values), cmap=CHOICE_CMAP, vmin=0, vmax=100, aspect="auto")
for (i, j), v in np.ndenumerate(pm_grid.values):
    if not np.isnan(v):
        ax.text(j, i, f"{v:.{p.decimals}f}", ha="center", va="center", fontsize=R["figure_font_size"] - 1.5,
                color=text_color_on(CHOICE_CMAP(v / 100)))
labels_ = [name(s) for s in rank_order]
ax.set_xticks(range(len(rank_order)), labels_, rotation=45, ha="right", rotation_mode="anchor")
ax.set_yticks(range(len(rank_order)), labels_)
ax.tick_params(length=0)
for spine in ax.spines.values():
    spine.set_visible(False)
ax.set_ylabel("Scenario 1", color=SCENARIO_1_COLOR, fontweight="bold")
ax.set_xlabel("Scenario 2", color=SCENARIO_2_COLOR, fontweight="bold")
bar = fig.colorbar(image, ax=ax, orientation="vertical", fraction=0.04, pad=0.02, aspect=25, shrink=0.8)
bar.set_label("Share choosing scenario 1 over scenario 2 [%]")
bar.set_ticks([0, 25, 50, 75, 100])
bar.outline.set_visible(False)
save(fig, "pairwise_report")

save(drivers_all_figure(), "drivers_all_report")

# drivers_lang_report: drivers_all_report for (a) Switzerland, (b) DE-CH, (c) FR-CH, each group centred on its own mean
# over all scenarios, rows in the national rank order, one x axis
lang_panels = {"national": "Switzerland", **{g.replace("-", "_"): g for g in LANGUAGE_GROUPS}}
fig, axes = plt.subplots(len(lang_panels), 1, figsize=(W, 8.6), sharex=True, layout="constrained")
for ax, (group, title), letter in zip(axes, lang_panels.items(), "abc"):
    d_g = ds[ds["group"] == group].set_index("scenario_id")[[*stack_color, "total"]]
    d_g.loc[REF] = 0.0
    drivers_all_panel(ax, (d_g - d_g.mean()).loc[list(nat.index)], stack_color)
    ax.text(-0.02, 1.01, f"({letter}) {title}", transform=ax.transAxes, ha="right", va="bottom", fontweight="bold")
axes[-1].set_xlabel(f"Contribution minus its mean over all scenarios [{DASH}]")
drivers_all_legend(fig, axes[0], stack_color)
save(fig, "drivers_lang_report")

# drivers_pairs_report: as drivers_shared, one row per scenario of report.driver_scenarios with one bar per group of
# report.stacked_drivers (colours and legend of drivers_all_report) and the total difference as diamond, all
# contributions to U(scenario) - U(reference) on one axis
d_p = ds[ds["group"] == "national"].set_index("scenario_id").loc[list(drv.index)]
if (d_p["total"] - drv["total"]).abs().max() > 1e-9:
    raise ValueError("drivers_stacked.csv and drivers.csv differ in the total difference")
slots = len(stack_color) + 1                       # the groups, then the diamond
h_p = 0.8 / slots
y_p = np.arange(len(d_p))
fig, ax = plt.subplots(figsize=(W, 4.2), layout="constrained")
for j, (label, c) in enumerate(stack_color.items()):
    ax.barh(y_p - 0.4 + (j + 0.5) * h_p, d_p[label], height=h_p * 0.92, color=c, edgecolor="white", linewidth=0.3,
            label=label, zorder=2)
ax.plot(d_p["total"], y_p - 0.4 + (slots - 0.5) * h_p, "D", color=TEXT_PRIMARY, markersize=4.5,
        markeredgecolor="white", markeredgewidth=0.6, label="Total difference", zorder=4)
for k in y_p:
    ax.axhspan(k - 0.5, k + 0.5, color=GRID if k % 2 else "none", alpha=0.35, linewidth=0, zorder=0)
zero_line(ax)
xgrid(ax)
ax.set_yticks(y_p, [name(s) for s in d_p.index])
ax.set_ylim(len(d_p) - 0.5, -0.5)
ax.tick_params(axis="y", length=0)
ax.spines["left"].set_visible(False)
ax.set_xlabel(f"Contribution to the utility difference to {name(REF)} [{DASH}]")
drivers_all_legend(fig, ax, stack_color, "Total difference")
save(fig, "drivers_pairs_report")

# drivers_all_today_report: drivers_all_report plus Today (variant main_variant) as the last row below a line; the
# terms of report.stacked_drivers.nuclear as a group of their own (taken out of their group, placed before it), 0 in
# the scenarios; Today minus the means of the scenarios (d_all unchanged). From today_comparison_drivers.csv (term_*:
# U(Today) - U(reference) per model term, the same coefficients as drivers_stacked.csv).
nuc = R["stacked_drivers"]["nuclear"]
nuc_groups = [g["label"] for g in stack_groups if set(g["terms"]) & set(nuc["terms"])]
d_scen = ds[ds["group"] == "national"].set_index("scenario_id")
if (d_scen[nuc_groups] != 0).any().any():
    raise ValueError(f"scenarios with contributions in {nuc_groups}: the split of {nuc['label']} is unknown")
d_raw = d_scen[[*stack_color, "total"]]
d_raw.loc[REF] = 0.0
mean_raw = d_raw.mean()
nuc_colors = {}
for label, c in stack_color.items():
    if label == nuc_groups[0]:
        nuc_colors[nuc["label"]] = nuc["color"]
    nuc_colors[label] = c
t_row = td.loc[v_main]
today_d = {g["label"]: sum(t_row[f"term_{t}"] for t in g["terms"] if t not in nuc["terms"]) for g in stack_groups}
today_d[nuc["label"]] = sum(t_row[f"term_{t}"] for t in nuc["terms"])
today_d["total"] = t_row["total"]
if abs(sum(v for k, v in today_d.items() if k != "total") - today_d["total"]) > 1e-9:
    raise ValueError(f"contributions of Today ({v_main}) do not add up to its utility difference")
today_d = {k: v - mean_raw.get(k, 0.0) for k, v in today_d.items()}
d_today = pd.concat([d_all.assign(**{nuc["label"]: 0.0}), pd.DataFrame(today_d, index=[TO["id"]])])
save(drivers_all_figure(d_today, nuc_colors, height=4.4, separated=1), f"drivers_all_today_report_{v_main}")

fig = plt.figure(figsize=(W, 7.4), layout="constrained")
panels = fig.subplot_mosaic([["a", "a"], ["b", "sep"]], gridspec_kw={
    "height_ratios": [len(nat), len(coef["attribute"].unique()) - len(sep)], "width_ratios": [4, 1]})
shares_panel(panels["a"], striped=True)
diff_ = coef[coef["group"] == "difference"].set_index("attribute")
for ax, items, rows in ((panels["b"], attrs, np.arange(len(attrs))), (panels["sep"], sep, rows_s)):
    stripes(ax, rows)
    for i, a in zip(rows, items):
        r = diff_.loc[a]
        ax.plot([r["low"], r["high"]], [i, i], color=TEXT_SECONDARY, linewidth=1.2, zorder=2)
        ax.plot(r["mean"], i, "o", color=TEXT_PRIMARY, markersize=4.5, markeredgewidth=0.9, zorder=3,
                markerfacecolor=TEXT_PRIMARY if r["excludes_zero"] else "white", markeredgecolor=TEXT_PRIMARY)
    zero_line(ax)
    ax.set_yticks(rows, [R["attribute_names"][a] for a in items])
    ax.tick_params(axis="y", length=0)
    ax.spines["left"].set_visible(False)
    xgrid(ax)
panels["b"].set_ylim(len(attrs) - 0.5, -0.5)
panels["sep"].set_ylim(panels["b"].get_ylim())
panels["b"].set_xlabel(f"Difference of the coefficients {de} − {fr} [utility per unit of attribute]")
panels["sep"].set_xlabel("\n".join(textwrap.wrap(R["language_separate_difference_label"], 16)))
for key_, letter in (("a", "(a)"), ("b", "(b)")):
    panels[key_].text(-0.02, 1.01, letter, transform=panels[key_].transAxes, ha="right", va="bottom",
                      fontweight="bold")
group_legend(fig)
save(fig, "language_shares_report")

save(support_map(values=True), "support_map_report")

# ---------------------------------------------------------------------------------------------------------------------
# Slides with the fonts of the slide versions (report.slides.font_scale):
# - mellot_fig2 (report.mellot_fig2, its size and sans-serif font): after Mellot et al. (2024), Fig. 2, per scenario
#   (a) annual system cost vs. the reference (system_costs.csv), (b) winter exports minus winter imports, (c) electricity
#   generation per technology, (d) fuel imports per carrier; groups of rows separated by lines, highlighted names bold
#   in highlight_color, one legend right; mellot_fig2_drivers: (a), (c), (d) plus the panel of drivers_all_slide
#   (contributions minus their mean over all scenarios) in the rows of mellot_fig2, legends below
# - coefficient_density (report.slides.wide): posterior densities of the part-worths of report.coefficient_density.group
#   (solid, labelled at the peak) and compare_group (dashed, same colour)
# ---------------------------------------------------------------------------------------------------------------------
SLIDE_RC = {k: plt.rcParams[k] * SLIDE_SCALE for k in
            ("font.size", "axes.labelsize", "xtick.labelsize", "ytick.labelsize", "legend.fontsize")}
o = R["mellot_fig2"]
mf = pd.read_csv(snakemake.input.mellot_fig2)
present = set(mf["scenario_id"])
groups_o = [[s for s in g if s in present] for g in o["groups"]]
groups_o = [g for g in groups_o if g]
rows_o = [s for g in groups_o for s in g]
y_o = np.arange(len(rows_o))
bounds_o = np.cumsum([len(g) for g in groups_o])[:-1] - 0.5     # lines between the groups (first: reference)


def panel(kind: str) -> pd.DataFrame:
    return mf[mf["panel"] == kind].pivot(index="scenario_id", columns="item", values="value").loc[rows_o]


def stacked(ax, values: pd.DataFrame, items: list) -> None:
    left = np.zeros(len(rows_o))
    for it in items:
        v = values[it["label"]].to_numpy()
        shown = v > o["min_segment_twh"]           # no outline for zero segments (numerical residue)
        ax.barh(y_o[shown], v[shown], left=left[shown], height=0.72, color=it["color"], edgecolor=TEXT_SECONDARY,
                linewidth=0.35, zorder=2)
        left += v
    ax.set_xlim(0, left.max() * 1.04)


cost_o = pd.read_csv(DATA["system_costs"]).set_index("scenario_id").loc[rows_o, "diff_bn_chf"]
drivers_o = d_all.loc[rows_o]                       # as drivers_all_slide: contributions minus their mean


def mellot_fig2(with_drivers: bool, report: bool = False) -> None:
    """mellot_fig2_slide; with_drivers: mellot_fig2_drivers_slide (report.mellot_fig2.drivers_slide_cm) without the
    winter deficit, with the panel of drivers_all_slide on the right and the legends below, side by side. report: the
    same figure as mellot_fig2[_drivers]_report (all names in the text colour, none highlighted)."""
    highlight = [] if report else o["highlight"]
    fig_w, fig_h = (v / CM for v in o["drivers_slide_cm" if with_drivers else "slide_cm"])
    kinds = ["cost", "generation", "fuels", "drivers"] if with_drivers else ["cost", "winter", "generation", "fuels"]
    width = {"cost": 1.9, "winter": 1.0, "generation": 2.6, "fuels": 1.15, "drivers": o["drivers_width_ratio"]}
    fig, axes = plt.subplots(1, len(kinds), figsize=(fig_w, fig_h), sharey=True, layout="constrained",
                             gridspec_kw={"width_ratios": [width[k] for k in kinds]})
    ax_ = dict(zip(kinds, axes))
    # (a) system cost vs. the reference, values at the bar ends (none for the reference itself)
    ax_c = ax_["cost"]
    ax_c.barh(y_o, cost_o, height=0.72, color=o["cost_color"], edgecolor=TEXT_SECONDARY, linewidth=0.35, zorder=2)
    span = cost_o.max() - cost_o.min()
    for yi, (s, v) in zip(y_o, cost_o.items()):
        if s != rows_o[0]:
            ax_c.text(v + (0.03 if v >= 0 else -0.03) * span, yi, f"{v:+.2f}".replace("-", "\u2212"),
                      ha="left" if v >= 0 else "right", va="center", fontsize=SLIDE_RC["xtick.labelsize"], zorder=3)
    ax_c.set_xlim(cost_o.min() - 0.62 * span, cost_o.max() + 0.38 * span)
    zero_line(ax_c)
    # (b) winter exports - winter imports
    if "winter" in ax_:
        ax_w = ax_["winter"]
        ax_w.barh(y_o, -panel("winter_twh")["Net imports"], height=0.72, color=o["winter_color"],
                  edgecolor=TEXT_SECONDARY, linewidth=0.35, zorder=2)
        ax_w.set_xlim(-10, 0)
        ax_w.set_xticks([-10, -5, 0])
    # (c) generation, (d) fuel imports
    stacked(ax_["generation"], panel("generation_twh"), o["generation"])
    ax_["generation"].xaxis.set_major_locator(matplotlib.ticker.MultipleLocator(20))
    stacked(ax_["fuels"], panel("fuel_imports_twh"), o["fuels"])
    ax_["fuels"].xaxis.set_major_locator(matplotlib.ticker.MultipleLocator(10))
    # (e) utility contributions minus their mean over all scenarios, diamond = utility minus the mean utility
    if "drivers" in ax_:
        ax_d = ax_["drivers"]
        pos, neg = np.zeros(len(rows_o)), np.zeros(len(rows_o))
        for label, c in stack_color.items():
            v = drivers_o[label].to_numpy()
            ax_d.barh(y_o, v, left=np.where(v >= 0, pos, neg), height=0.72, color=c, edgecolor="white",
                      linewidth=0.5, zorder=2)
            pos, neg = pos + np.clip(v, 0, None), neg + np.clip(v, None, 0)
        ax_d.plot(drivers_o["total"], y_o, "D", color=TEXT_PRIMARY, markersize=6, markeredgecolor="white",
                  markeredgewidth=0.8, zorder=4)
        zero_line(ax_d)
        lo_d, hi_d = min(neg.min(), drivers_o["total"].min()), max(pos.max(), drivers_o["total"].max())
        ax_d.set_xlim(lo_d - 0.06 * (hi_d - lo_d), hi_d + 0.06 * (hi_d - lo_d))
        ax_d.xaxis.set_major_locator(matplotlib.ticker.MultipleLocator(0.1))
    titles = {"cost": f"Annual system cost\nvs. {name(rows_o[0])}", "winter": "Winter deficit",
              "generation": "Electricity generation\nin Switzerland", "fuels": "Fuel imports",
              "drivers": "Utility\nvs. mean"}
    xlabels = {"cost": "[bn CHF/a]", "winter": "Winter exports \u2212\nwinter imports [TWh]", "generation": "[TWh/a]",
               "fuels": "[TWh/a]", "drivers": f"[{DASH}]"}
    for kind, ax in ax_.items():
        ax.set_title(titles[kind], fontsize=SLIDE_RC["axes.labelsize"], loc="center")
        ax.set_xlabel(xlabels[kind])
        xgrid(ax)
        ax.tick_params(axis="y", length=0)
        ax.spines["left"].set_visible(False)
        for i, yb in enumerate(bounds_o):
            ax.axhline(yb, color=TEXT_SECONDARY, linewidth=1.0 if i == 0 else 0.8,
                       linestyle="-" if i == 0 else (0, (4, 3)), zorder=3)
    ax_c.set_yticks(y_o, [name(s) for s in rows_o])
    for tick, s in zip(ax_c.get_yticklabels(), rows_o):
        tick.set_color(o["highlight_color"] if s in highlight else TEXT_PRIMARY)
        tick.set_fontweight("bold" if s in highlight else "normal")
    ax_c.invert_yaxis()
    fig.align_xlabels(axes)
    if with_drivers:
        # legends below, side by side: generation (left), fuel imports (centre), the attribute groups with the
        # diamond of drivers_all_slide (right), each with a bold title
        style = dict(handlelength=1.2, handletextpad=0.5, columnspacing=1.0, labelspacing=0.3, alignment="left")
        patches = lambda items: [Patch(facecolor=i["color"], edgecolor=TEXT_SECONDARY, linewidth=0.35) for i in items]
        h2 = [Patch(facecolor=c, edgecolor="white", linewidth=0.5) for c in stack_color.values()]
        h2.append(Line2D([], [], marker="D", linestyle="none", color=TEXT_PRIMARY, markersize=6,
                         markeredgecolor="white", markeredgewidth=0.8))
        legends = [
            fig.legend(patches(o["generation"]), [g["label"] for g in o["generation"]], loc="outside lower left",
                       ncol=3, title="Generation", **style),
            fig.legend(patches(o["fuels"]), [f["label"] for f in o["fuels"]], loc="outside lower center", ncol=1,
                       title="Fuel imports", **style),
            fig.legend(h2, [*stack_color, "Utility minus mean"], loc="outside lower right", ncol=3,
                       title="Utility vs. mean", **style)]
        for leg in legends:
            leg.get_title().set_fontweight("bold")
        if report:
            save(fig, "mellot_fig2_drivers_report")
        else:
            save_slide(fig, "mellot_fig2_drivers", scale=1.0)
        return
    # one legend right: generation, then fuel imports, each under a bold header
    blank = Patch(visible=False)
    handles = [blank] + [Patch(facecolor=g["color"], edgecolor=TEXT_SECONDARY, linewidth=0.35) for g in o["generation"]]
    labels_l = ["Generation"] + [g["label"].replace(" electricity ", " electricity\n") for g in o["generation"]]
    handles += [blank, blank] + [Patch(facecolor=f["color"], edgecolor=TEXT_SECONDARY, linewidth=0.35)
                                 for f in o["fuels"]]
    labels_l += ["", "Fuel imports"] + [f["label"] for f in o["fuels"]]
    leg = fig.legend(handles, labels_l, loc="outside right center", handlelength=1.2, handletextpad=0.5,
                     labelspacing=0.3, borderaxespad=0.2)
    for text in leg.get_texts():
        if text.get_text() in ("Generation", "Fuel imports"):
            text.set_fontweight("bold")
    if report:
        save(fig, "mellot_fig2_report")
    else:
        save_slide(fig, "mellot_fig2", scale=1.0)

with plt.rc_context({**SLIDE_RC, "font.family": "sans-serif", "font.sans-serif": o["font_family"],
                     "mathtext.fontset": "dejavusans"}):
    mellot_fig2(with_drivers=False)
    mellot_fig2(with_drivers=True)
    mellot_fig2(with_drivers=False, report=True)
    mellot_fig2(with_drivers=True, report=True)

cd_ = R["coefficient_density"]
draws = pd.read_csv(DATA["coefficient_draws"])
terms_d = list(cd_["colors"])


def kde(x: np.ndarray, grid: np.ndarray) -> np.ndarray:
    """Gaussian kernel density with Scott's bandwidth."""
    h = x.std(ddof=1) * len(x) ** (-1 / 5)
    return np.exp(-0.5 * ((grid[:, None] - x[None, :]) / h) ** 2).sum(axis=1) / (len(x) * h * np.sqrt(2 * np.pi))


groups_d = [g for g in (cd_["group"], cd_["compare_group"]) if g]
values_d = draws[draws["group"].isin(groups_d)][terms_d].to_numpy()
pad_d = 0.04 * (values_d.max() - values_d.min())
grid_d = np.linspace(values_d.min() - pad_d, max(values_d.max(), 0) + pad_d, 800)
with plt.rc_context(SLIDE_RC):
    fig, ax = plt.subplots(figsize=(wide_w, wide_h), layout="constrained")
    peaks, curves = [], []
    for g, style in zip(groups_d, ["-", "--"]):
        d_g = draws[draws["group"] == g]
        for t in terms_d:
            dens = kde(d_g[t].to_numpy(), grid_d)
            ax.plot(grid_d, dens, style, color=cd_["colors"][t], linewidth=2.2 if style == "-" else 1.6, zorder=3)
            curves.append(dens)
            if style == "-":
                peaks.append((grid_d[dens.argmax()], dens.max(), t))
    top = max(p_[1] for p_ in peaks)
    ax.set_xlim(grid_d[0], grid_d[-1])
    ax.set_ylim(0, top * 1.55)                      # room for the labels above the peaks
    zero_line(ax)
    xgrid(ax)
    ax.set_xlabel("Part-worth utility")
    ax.set_yticks([])
    ax.spines["left"].set_visible(False)
    n_draws = int((draws["group"] == cd_["group"]).sum())
    note = f"{cd_['group']}, " + f"{n_draws:,}".replace(",", "’") + " posterior draws"
    if len(groups_d) > 1:
        ax.legend([Line2D([], [], color=TEXT_PRIMARY, linewidth=2.2),
                   Line2D([], [], color=TEXT_PRIMARY, linestyle="--", linewidth=1.6)], groups_d, loc="upper left",
                  handlelength=2.2)
    else:
        ax.text(0.01, 0.97, note, transform=ax.transAxes, ha="left", va="top", color=TEXT_SECONDARY)
    # labels near the peaks: per label (highest peak first) the candidate position above the peak (shifted left /
    # right, raised step by step) that overlaps least with the placed labels, the curves and the note; a thin leader
    # in the colour of the curve where the label is not directly above its peak
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    to_px = ax.transData.transform
    curve_px = np.vstack([to_px(np.column_stack([grid_d, c]))[c > 0.01 * top] for c in curves])
    placed = [t_.get_window_extent(renderer) for t_ in ax.texts]
    if ax.get_legend() is not None:
        placed.append(ax.get_legend().get_window_extent(renderer))
    axes_box = ax.get_window_extent(renderer)
    leaders = np.empty((0, 2))                      # points of the drawn leaders (obstacles for later labels)

    def leader(b, px_, py_):
        """Leader from the lower edge of label box b to the peak (pixels), sampled."""
        start = np.array([np.clip(px_, b.x0 + 4, b.x1 - 4), b.y0 + 2])
        return start, start + np.linspace(0, 1, 25)[:, None] * (np.array([px_, py_]) - start)

    def inside(pts, b) -> int:
        return int(((pts[:, 0] > b.x0) & (pts[:, 0] < b.x1) & (pts[:, 1] > b.y0) & (pts[:, 1] < b.y1)).sum())

    for x_, y_, t in sorted(peaks, key=lambda p_: -p_[1]):
        txt = ax.text(x_, y_, R["attribute_names"][t], ha="center", va="bottom", color=TEXT_PRIMARY, zorder=5)
        w_ = txt.get_window_extent(renderer).width
        px_, py_ = to_px((x_, y_))
        best = None
        for k in range(40):
            for f in (0, -0.55, 0.55, -1.1, 1.1, -1.7, 1.7):
                cx, cy = px_ + f * w_, py_ + 6 + k * 9
                txt.set_position(ax.transData.inverted().transform((cx, cy)))
                b = txt.get_window_extent(renderer).expanded(1.04, 1.12)
                if b.x0 < axes_box.x0 or b.x1 > axes_box.x1 or b.y1 > axes_box.y1:
                    continue
                _, line = leader(b, px_, py_)
                crossed = sum(inside(line[:-3], o_) for o_ in placed)   # own leader through other labels
                score = (1000 * (sum(b.overlaps(o_) for o_ in placed) + inside(leaders, b)) + 100 * crossed
                         + 3 * inside(curve_px, b) + 0.3 * k + 2 * abs(f))
                if best is None or score < best[0]:
                    best = (score, cx, cy, b)
        _, cx, cy, b = best
        txt.set_position(ax.transData.inverted().transform((cx, cy)))
        placed.append(b)
        if cy - py_ > 14 or abs(cx - px_) > 0.3 * w_:
            start, line = leader(b, px_, py_)
            leaders = np.vstack([leaders, line])
            lx, ly = ax.transData.inverted().transform(start)
            ax.plot([lx, x_], [ly, y_], color=cd_["colors"][t], linewidth=1.0, zorder=4)
    save_slide(fig, "coefficient_density", scale=1.0)
