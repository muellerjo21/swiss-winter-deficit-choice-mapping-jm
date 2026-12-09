"""Figures of the results chapter: the build figures fig2, fig3, fig4, fig7, fig9 and fig11 of the regional main
analysis, drawn by their own functions (src/make_graphics.py) with the same data, exported with plot_style.ReportExport
(no titles, 16 cm wide) under the names of report.build_figures; plus the fairness figure in the style of fig2."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

sys.path.insert(0, str(Path(snakemake.scriptdir).parent / "src"))
import make_graphics as mg
from make_graphics import (CONTRIBUTIONS_CENTERED_NOTE, contributions_regional_note, display_name, figure_settings,
                           footnote, mobile_share_note)
from plot_style import GRID, SERIES, TEXT_PRIMARY, TEXT_SECONDARY, ReportExport, use_font


def fig_fairness(fair: pd.DataFrame, rankings: pd.DataFrame, fs, region_names: dict, name: str) -> None:
    """Per scenario (figure order as fig2): range of the regional shares choosing it over the best other scenario of
    the region (line), every region (tick), the lowest region (point) and the regions that host the plants (open
    markers); #n = national rank. Style of fig2 (src/make_graphics.fig_forest)."""
    df = rankings.set_index("scenario_id").loc[list(fs.order)].reset_index()
    y = np.arange(len(df))[::-1]
    affected = list(fair.loc[fair["affected"], "region"].drop_duplicates())
    markers = dict(zip(affected, ["^", "D", "s", "v", "P"]))
    fig, ax = plt.subplots(figsize=(6.5, 5.2))
    for yi, (_, r) in zip(y, df.iterrows()):
        s = r["scenario_id"]
        g = fair[fair["scenario_id"] == s]
        c = fs.color(s)
        v = 100 * g["p_vs_best"]
        ax.plot([v.min(), v.max()], [yi, yi], color=c, lw=2, solid_capstyle="round")
        ax.plot(v, [yi] * len(v), "|", color=c, markersize=6, alpha=0.6)
        for region, mk in markers.items():
            ax.plot(100 * g.loc[g["region"] == region, "p_vs_best"].iloc[0], yi, mk, color=TEXT_PRIMARY,
                    mfc="white", markersize=5, markeredgewidth=1.1, zorder=4)
        ax.plot(v.min(), yi, "o", color=c, markersize=7, markeredgecolor="white", markeredgewidth=1.5, zorder=5)
        ax.text(1.0, yi, f"#{int(r['rank_national'])}", transform=ax.get_yaxis_transform(), ha="left",
                va="center", fontsize=8.5, color=TEXT_SECONDARY)
    ax.axvline(50, color=TEXT_SECONDARY, lw=0.8)
    ax.set_yticks(y)
    ax.set_yticklabels([display_name(s) for s in df["scenario_id"]])
    ax.set_ylim(-0.6, len(df) - 0.4)
    ax.xaxis.grid(True, color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.spines["left"].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.set_xlabel("Share choosing the scenario over the best other scenario of the region (%)")
    handles = [plt.Line2D([], [], marker="o", ls="none", color=TEXT_SECONDARY, markeredgecolor="white", markersize=7,
                          label="Lowest region")]
    handles += [plt.Line2D([], [], marker=mk, ls="none", color=TEXT_PRIMARY, mfc="white", markersize=5,
                           label=region_names[r]) for r, mk in markers.items()]
    ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=len(handles), frameon=False)
    fig.tight_layout()
    footnote(fig, "Line: range over the regions; ticks: regions; #n = national rank. Open markers: regions with "
             "alpine PV plants in Alpine PV.", fs, y=-0.04)
    mg.save(fig, name, None)


if __name__ == "__main__":
    p = snakemake.params
    inp = snakemake.input
    use_font(inp.font, p.font)                     # report.font, as all figures of the text
    attributes = pd.read_csv(inp.attributes)
    cost = attributes.drop_duplicates("scenario_id").set_index("scenario_id")["mellot_cost_change_pct"].reindex(
        p.scenario_ids)
    fs = figure_settings("regional", p, cost)
    rankings = pd.read_csv(inp.rankings)
    contrib = pd.read_csv(inp.contributions)
    labels = [c for c in contrib.columns if c not in ("group", "scenario_id", "total")]
    contributions = {g: d.set_index("scenario_id")[labels] for g, d in contrib.groupby("group")}
    targets = {source: t for source, t in p.targets.items() if source != p.language_map_name}
    with ReportExport([mg], targets, Path(snakemake.output.pdf[0]).parent, Path(snakemake.output.preview[0]).parent,
                      p.width_in, p.preview_dpi, p.min_font):
        mg.fig_forest(rankings, fs, None)
        mg.fig_contributions(contributions, fs, True, "fig3_utility_contributions",
                             CONTRIBUTIONS_CENTERED_NOTE + contributions_regional_note(fs.ticino)
                             + mobile_share_note(p.mobile_share), None,
                             stacked=p.targets["fig3_utility_contributions_regional"].get("stacked", False))
        mg.fig_slope_regions(rankings, fs, None)
        mg.fig_rank1_by_region(pd.read_csv(inp.regions), fs, None, {s: SERIES[i] for s, i in p.rank1_colors.items()})
        fig9 = p.targets["fig9_pairwise_choice_probability_regional"]
        mg.fig_pairwise_matrix(pd.read_csv(inp.matrix), fs, None, p.decimals,
                               show_interval=fig9.get("show_interval", True), cell_unit=fig9.get("cell_unit", "%"),
                               full=fig9.get("full", False))
        mg.fig_rank_by_weather_year(pd.read_csv(inp.weather), p.weather_years, p.weather_year, fs, None)
        fig_fairness(pd.read_csv(inp.fairness), rankings, fs, p.region_names, p.fairness_name)
    # slide version of fig9 (report.slides.pairwise): own export with the PNG in report.slides.png_dir
    slide = {**p.slides["pairwise"],
             "font_scale": p.slides["pairwise"]["font_scale"] * p.slides["pairwise"]["slide_font_scale"]}
    slide_name = "fig9_pairwise_choice_probability_slide"
    with ReportExport([mg], {slide_name + fs.suffix: slide}, Path(snakemake.output.slide_pdf).parent,
                      Path(snakemake.output.slide_png).parent, p.width_in, p.slides["dpi"], p.min_font):
        mg.fig_pairwise_matrix(pd.read_csv(inp.matrix), fs, None, p.decimals, name=slide_name,
                               show_interval=slide["show_interval"], cell_unit=slide["cell_unit"], full=slide["full"],
                               colorbar=slide["colorbar"], figsize=slide["figsize"],
                               cell_aspect=slide["cell_aspect"], wrap_labels=slide["wrap_labels"],
                               cell_weight=slide["cell_weight"])
