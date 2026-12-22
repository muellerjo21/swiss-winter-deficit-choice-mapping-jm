"""Results chapter (build/04_Results.tex): the template report/04_Results_template.tex with every placeholder <<key>>
replaced by the LaTeX form of the number in build/data/report/results_numbers.csv (src/report.render). Stops if a key
is unknown or if a figure or table the text includes is not an output of the pipeline (matched by file name: the text
uses the folders of the Overleaf project, figures/ and tables/). Tables are written into the text: every
\\input{tables/...} of the template is replaced by the content of the table file of the same name."""
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(snakemake.scriptdir).parent / "src"))
from report import render

if __name__ == "__main__":
    template = "".join(line for line in Path(snakemake.input.template).read_text().splitlines(keepends=True)
                       if not line.startswith("%%"))           # comments of the template only
    header = (f"% Generated from {snakemake.input.template} by rule report_text (scripts/report_text.py); every number "
              f"comes from\n% {snakemake.input.numbers}. Do not edit: change the template and re-run the pipeline.\n"
              "% Preamble needs graphicx and booktabs.\n")
    text = header + render(template, pd.read_csv(snakemake.input.numbers, keep_default_na=False))
    produced = {Path(f).name for f in [*snakemake.input.figures, *snakemake.input.tables]}
    included = [*re.findall(r"\\includegraphics(?:\[[^]]*\])?\{([^}]+)\}", text),
                *re.findall(r"\\input\{([^}]+)\}", text)]
    missing = [f for f in included if Path(f).name not in produced]
    if missing:
        raise FileNotFoundError(f"included in the text but not produced by the pipeline: {missing}")
    tables = {Path(f).name: f for f in snakemake.input.tables}

    def inline(match):
        """Content of the table file, indented like the \\input line it replaces."""
        indent, path = match.group(1), match.group(2)
        if Path(path).name not in tables:
            return match.group(0)
        body = Path(tables[Path(path).name]).read_text().rstrip("\n").splitlines()
        return "\n".join([f"{indent}% {path}", *(f"{indent}{line}" for line in body)])

    text = re.sub(r"^([ \t]*)\\input\{([^}]+)\}[ \t]*$", inline, text, flags=re.M)
    Path(snakemake.output[0]).parent.mkdir(parents=True, exist_ok=True)
    Path(snakemake.output[0]).write_text(text)
