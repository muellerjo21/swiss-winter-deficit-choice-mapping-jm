"""Tests of the results chapter (rules report_numbers, report_figures, report_text): every number of the text comes
from build/data/report/results_numbers.csv, the numbers agree with the pipeline tables, every figure and table is produced and
referenced before it appears, and references and citations use only the allowed labels and keys.

Pytest fixtures are provided from within the test runner.
"""
import re
from pathlib import Path

import pandas as pd

TOL = 1e-12


def _body(template: str) -> str:
    """Template without its comments (lines starting with %)."""
    return "\n".join(line for line in template.splitlines() if not line.lstrip().startswith("%"))


def test_text_is_fully_rendered(report_text):
    assert "<<" not in report_text and ">>" not in report_text


def test_template_has_no_literal_numbers(report_template, report_settings):
    """Outside the placeholders the template contains no digits except fixed names and definitions
    (report.template_literals, e.g. "rank~1", "5\\,TWh")."""
    s = re.sub(r"<<[^>]+>>", "", _body(report_template))
    s = re.sub(r"\\(ref|label|cite|includegraphics|input)(\[[^]]*\])?\{[^}]*\}", "", s)
    for literal in report_settings["template_literals"]:
        s = s.replace(literal, "")
    assert re.findall(r"\d", s) == []


def test_numbers_registry_is_complete(report_numbers):
    assert report_numbers["key"].is_unique
    assert report_numbers["tex"].notna().all() and (report_numbers["tex"] != "").all()


def test_numbers_match_pipeline_tables(report_numbers, rankings_regional, pairwise_matrix, report_settings):
    n = report_numbers.set_index("key")
    rk = rankings_regional.set_index("scenario_id")
    ref = report_settings["reference_scenario"]
    first = rk["rank_national"].idxmin()
    assert first == ref
    assert abs(float(n.loc["nat.alpine_pv.p1", "value"]) - rk.loc[ref, "p_rank1_national"]) < TOL
    assert abs(float(n.loc["nat.alpine_pv.u", "value"]) - rk.loc[ref, "utility_national"]) < TOL
    m = pairwise_matrix[(pairwise_matrix["scenario_1"] == ref) & (pairwise_matrix["scenario_2"] == "policy_mix")]
    assert abs(float(n.loc["pw.alpine_pv.mix.p", "value"]) - m["p_mean"].iloc[0]) < TOL


def test_tie_groups_match_documented_script(report_tie_groups, docs_tie_groups):
    """Draw-based tie groups of the pipeline = docs/tie_groups.csv (scripts/adjacent_pairs.py)."""
    nat = report_tie_groups[report_tie_groups["group"] == "national"]
    merged = nat.merge(docs_tie_groups, on=["weather_year", "rank"], suffixes=("", "_doc"))
    assert len(merged) == len(docs_tie_groups) == len(nat)
    assert (merged["scenario_id"] == merged["scenario_id_doc"]).all()
    assert (merged["tie_group"] == merged["tie_group_doc"]).all()


def _prose(text: str) -> str:
    """Text without comment lines (commented-out alternatives)."""
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("%"))


def test_figures_and_tables_are_included(report_text, report_outputs):
    """Every figure is included (by file name), every table is written into the text (content of its table file)."""
    figures = {Path(f).name for f in report_outputs if f.endswith(".pdf")}   # all figures the pipeline produces
    tables = [f for f in report_outputs if f.endswith(".tex")]
    assert {Path(f).name for f in re.findall(r"\\includegraphics(?:\[[^]]*\])?\{([^}]+)\}", report_text)} <= figures
    assert re.findall(r"\\input\{([^}]+)\}", report_text) == []
    lines = [line.strip() for line in report_text.splitlines()]
    for path in tables:
        body = [line.strip() for line in Path(path).read_text().strip().splitlines()]
        start = lines.index(body[0])
        assert lines[start:start + len(body)] == body, path


def test_every_float_is_referenced_before_it_appears(report_text):
    text = _prose(report_text)
    for env in re.finditer(r"\\begin\{(figure|table)\}.*?\\end\{\1\}", text, re.S):
        label = re.search(r"\\label\{([^}]+)\}", env.group(0)).group(1)
        first_ref = text.find(f"\\ref{{{label}}}")
        assert 0 <= first_ref < env.start(), f"{label} is not referenced before it appears"


def test_references_and_citations_are_defined(report_text, methods_text, bib_text):
    """Every \\ref is defined in the text or in the Methods chapter, every \\cite key is in the bibliography."""
    text = _prose(report_text)
    defined = set(re.findall(r"\\label\{([^}]+)\}", text)) | set(re.findall(r"\\label\{([^}]+)\}", methods_text))
    for ref in re.findall(r"\\ref\{([^}]+)\}", text):
        assert ref in defined, ref
    keys_bib = set(re.findall(r"@\w+\{\s*([^,\s]+)\s*,", bib_text))
    for keys in re.findall(r"\\cite\{([^}]+)\}", text):
        for key in keys.split(","):
            assert key.strip() in keys_bib, key


def test_structure_as_methods(report_text, methods_text):
    """\\chapter with \\section as in the Methods chapter, at most three paragraphs per section, no "This section"."""
    assert re.search(r"\\chapter\{Methods\}", methods_text)
    text = _prose(report_text)
    assert re.search(r"\\chapter\{Results\}\\label\{sec:results\}", text)
    assert "\\subsection" not in text
    intro, *sections = re.split(r"\\section\{", text)
    for part in sections:
        body = re.sub(r"\\begin\{(figure|table)\}.*?\\end\{\1\}", "", part, flags=re.S)
        paragraphs = [p for p in re.split(r"\n\s*\n", body.split("\n", 1)[1]) if p.strip()]
        assert len(paragraphs) <= 3, part[:40]
    first = [p for p in re.split(r"\n\s*\n", intro.split("\\label{sec:results}", 1)[1]) if p.strip()][0]
    assert not first.strip().startswith("This section")


def test_style(report_text):
    """No first person, no semicolons in the prose, Figure~/Table~/Section~ with a tilde."""
    prose = "\n".join(line for line in report_text.splitlines() if not line.lstrip().startswith("%"))
    assert not re.search(r"\b(we|our|us)\b", prose, re.I)
    assert ";" not in prose
    assert not re.search(r"\b(Fig\.|Figure \\ref|Table \\ref|Section \\ref)", prose)
