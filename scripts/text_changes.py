"""List of the changes of the results text between two states of the report numbers (e.g. before and after a change of
config excluded_scenarios), for editing the text by hand: per section of the template every placeholder whose value
changes (old -> new, with the text around it), the sentences of the template that name an excluded scenario, the
changed rows of the tables, and the new choice shares and the support map values.

Usage (project root):
    python scripts/text_changes.py OLD_NUMBERS_CSV OLD_TABLES_DIR OUT_MD
with the current numbers, tables and data of config report.output (build/data/report)."""
import difflib
import re
import sys
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG = yaml.safe_load((ROOT / "config" / "default.yaml").read_text())
R = CONFIG["report"]
NAMES = CONFIG["figures"]["display_names"]
REPORT_DIR = ROOT / Path(R["output"]["numbers"]).parent


def sections(template: str) -> list:
    """(section title, text) in the order of the template."""
    parts = re.split(r"\\section\{([^}]*)\}", template)
    return [(f"4.{i} {title}", body) for i, (title, body) in enumerate(zip(parts[1::2], parts[2::2]), start=1)]


def context(text: str, start: int, end: int, width: int = 70) -> str:
    before = re.sub(r"<<([^>]*)>>", r"[\1]", text[max(0, start - width):start]).replace("\n", " ")
    after = re.sub(r"<<([^>]*)>>", r"[\1]", text[end:end + 30]).replace("\n", " ")
    return f"…{before}**[·]**{after}…"


def main(old_csv: str, old_tables: str, out_md: str) -> None:
    old = pd.read_csv(old_csv, dtype=str, keep_default_na=False).set_index("key")["tex"]
    new = pd.read_csv(REPORT_DIR / "results_numbers.csv", dtype=str, keep_default_na=False).set_index("key")["tex"]
    template = (ROOT / R["template"]).read_text()
    excluded = [NAMES[s] for s in CONFIG["excluded_scenarios"]]
    lines = ["# Changes of the results text", "",
             f"Excluded scenarios: {', '.join(excluded)}. Old: `{old_csv}`; new: `{(REPORT_DIR / 'results_numbers.csv').relative_to(ROOT)}`.",
             "Per section every placeholder `<<key>>` of `" + R["template"] + "` whose value changes, in the order of the "
             "text; [·] marks its position in the sentence. 'removed' = the number no longer exists (the sentence "
             "has to change).", ""]
    for title, body in sections(template):
        rows, seen = [], set()
        for m in re.finditer(r"<<([^>]+)>>", body):
            key = m.group(1)
            if key in seen:
                continue
            seen.add(key)
            a, b = old.get(key, "(new)"), new.get(key, "removed")
            if a != b:
                rows.append(f"| `{key}` | {a} | {b} | {context(body, m.start(), m.end())} |")
        named = [s.strip() for s in re.split(r"(?<=\.)\s+", body) if any(n in s for n in excluded)]
        lines += [f"## {title}", ""]
        if rows:
            lines += ["| Key | Old | New | Text |", "|---|---|---|---|", *rows, ""]
        else:
            lines += ["No changed number.", ""]
        if named:
            lines += ["Sentences that name the excluded scenario:", "", *[f"- {s}" for s in named], ""]
    lines += ["## Tables", ""]
    new_tables = ROOT / R["output"]["tables"]
    for path in sorted(Path(old_tables).glob("*.tex")):
        current = new_tables / path.name
        if not current.exists():
            lines += [f"### {path.name}", "", "No longer produced.", ""]
            continue
        diff = [d for d in difflib.unified_diff(path.read_text().splitlines(), current.read_text().splitlines(),
                                                lineterm="", n=0) if d[:1] in "+-" and d[:3] not in ("+++", "---")]
        lines += [f"### {path.name}", ""]
        lines += ["```diff", *diff, "```", ""] if diff else ["Unchanged.", ""]
    shares = pd.read_csv(REPORT_DIR / "choice_shares.csv")
    lines += ["## New: choice shares among all scenarios", "",
              f"Mean and {100 * CONFIG['utility']['credible_interval']:g} % HDI, equal share "
              f"1/{shares['n_scenarios'].iloc[0]} = {100 / shares['n_scenarios'].iloc[0]:.1f} %.", "",
              "| Scenario | " + " | ".join(shares["group"].unique()) + " |",
              "|---|" + "---|" * shares["group"].nunique()]
    pivot = {g: d.set_index("scenario_id") for g, d in shares.groupby("group", sort=False)}
    order = pivot["national"].sort_values("share_mean", ascending=False).index
    for s in order:
        cells = [f"{100 * d.loc[s, 'share_mean']:.1f} % ({100 * d.loc[s, 'share_low']:.1f}–"
                 f"{100 * d.loc[s, 'share_high']:.1f})" for d in pivot.values()]
        lines.append(f"| {NAMES[s]} | " + " | ".join(cells) + " |")
    fair = pd.read_csv(REPORT_DIR / "fairness.csv")
    ref = R["reference_scenario"]
    sup = fair[fair["scenario_id"] == ref].sort_values("p_vs_best", ascending=False)
    lines += ["", f"## New: map of support for {NAMES[ref]}", "",
              f"Share choosing {NAMES[ref]} over the best other scenario of the region.", "",
              "| Region | Share | Best other scenario | Rank of " + NAMES[ref] + " |", "|---|---|---|---|"]
    for _, r in sup.iterrows():
        lines.append(f"| {r['region']} ({R['region_names'][r['region']].replace('~', ' ')}) | "
                     f"{100 * r['p_vs_best']:.1f} % | {NAMES[r['best_other']]} | {r['rank']} |")
    Path(out_md).write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:])
