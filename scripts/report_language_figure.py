"""Figure of the results chapter: the language map fig12 (src/language_map.py) with the same data as rule language_map,
exported with plot_style.ReportExport (no titles, 16 cm wide) under the name of report.build_figures. Runs in
envs/maps.yaml."""
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(snakemake.scriptdir).parent / "src"))
import language_map as lm
from plot_style import ReportExport, use_font


if __name__ == "__main__":
    p = snakemake.params
    use_font(snakemake.input.font, p.font)         # report.font, as all figures of the text
    b = p.boundaries
    cantons = lm.load_cantons(snakemake.input.boundaries, b["member"], b["layer"], p.crs, p.tolerance)
    borders = lm.language_borders(snakemake.input.boundaries, b["member"], p.areas["municipality_layer"], p.crs,
                                  p.tolerance, pd.read_csv(snakemake.input.municipalities))
    release = re.search(r"swissboundaries3d_(\d{4}-\d{2})", b["url"]).group(1)
    with ReportExport([lm], {p.name: p.target}, Path(snakemake.output.pdf).parent,
                      Path(snakemake.output.preview).parent, p.width_in, p.preview_dpi, p.min_font):
        lm.fig_language_map(cantons, pd.read_csv(snakemake.input.cantons), borders, p.languages, p.areas, p.ticino,
                            p.choice_model, p.coefficients, release, None, p.name, None)
