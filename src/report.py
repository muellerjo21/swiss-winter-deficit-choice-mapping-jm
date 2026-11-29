"""Numbers of the results chapter (rules report_numbers, report_figures, report_text): posterior summaries that the
pipeline tables do not contain (order of neighbouring ranks, tie groups, pairwise choice probabilities of chosen
pairs, coefficients per language group and their difference), the number registry with its rounding rules, and the
rendering of the text template. numpy/pandas only, so that every conda environment and the tests can use it."""
import re

import numpy as np
import pandas as pd

from intervals import credible_interval


# ---------------------------------------------------------------------------------------------------------------------
# Posterior summaries
# ---------------------------------------------------------------------------------------------------------------------

def adjacent_pairs(points: pd.Series, samples: pd.DataFrame) -> pd.DataFrame:
    """Neighbouring ranks by posterior-mean utility (points: scenario -> utility; samples: draws x scenarios): utility
    difference and share of draws in which the higher-ranked scenario A has the higher utility."""
    order = points.sort_values(ascending=False)
    rows = []
    for rank, (a, b) in enumerate(zip(order.index[:-1], order.index[1:]), start=1):
        rows.append({"rank_a": rank, "scenario_a": a, "scenario_b": b, "utility_diff": order[a] - order[b],
                     "p_a_higher_utility": float((samples[a] > samples[b]).mean())})
    return pd.DataFrame(rows)


def tie_groups(pairs: pd.DataFrame, threshold: float, tolerance: float) -> pd.DataFrame:
    """Groups of tied neighbouring ranks (report.tie_threshold, report.tie_utility_tolerance): B joins the group of A
    if A has the higher utility in fewer than `threshold` of the draws or their mean utilities differ by less than
    `tolerance`. Columns rank, scenario_id, tie_group (1 = group of rank 1)."""
    group = 1
    rows = [{"rank": 1, "scenario_id": pairs["scenario_a"].iloc[0], "tie_group": group}]
    for _, p in pairs.iterrows():
        tied = p["p_a_higher_utility"] < threshold or abs(p["utility_diff"]) < tolerance
        group += 0 if tied else 1
        rows.append({"rank": int(p["rank_a"]) + 1, "scenario_id": p["scenario_b"], "tie_group": group})
    return pd.DataFrame(rows)


def tie_group_spans(ties: pd.DataFrame) -> list[tuple[int, int]]:
    """(first rank, last rank) of every tie group, in rank order."""
    return [(int(g["rank"].min()), int(g["rank"].max())) for _, g in ties.groupby("tie_group", sort=True)]


def pairwise_choice(region_samples: dict, weights: pd.Series, a: str, b: str, probability: float,
                    interval_type: str) -> dict:
    """Share of citizens choosing A over B: per draw and region logistic(u_A - u_B), population-weighted over the
    regions (weights), then mean and credible interval over the draws (as rule pairwise_regional)."""
    per_draw = sum(weights[r] / (1 + np.exp(-(region_samples[r][a] - region_samples[r][b]))) for r in weights.index)
    low, high = credible_interval(per_draw, probability, interval_type)
    return {"p_mean": float(np.mean(per_draw)), "p_low": low, "p_high": high}


def coefficient_summary(samples: dict, scale: dict, terms: list, groups: tuple, probability: float,
                        interval_type: str) -> pd.DataFrame:
    """Coefficients in real units (beta / sigma, utility per unit of the raw attribute) of the two groups and their
    difference groups[0] - groups[1], draw by draw: mean and credible interval; excludes_zero = interval without 0."""
    first, second = groups
    rows = []
    for t in terms:
        draws = {first: np.asarray(samples[first][t]) / scale[t], second: np.asarray(samples[second][t]) / scale[t]}
        draws["difference"] = draws[first] - draws[second]
        for name, x in draws.items():
            low, high = credible_interval(x, probability, interval_type)
            rows.append({"attribute": t, "group": name, "mean": float(np.mean(x)), "low": low, "high": high,
                         "excludes_zero": bool(low > 0 or high < 0)})
    return pd.DataFrame(rows)


def contribution_differences(contributions: pd.DataFrame, reference: str, scenarios: list,
                             columns: list) -> pd.DataFrame:
    """Contribution of every attribute group (columns) to the utility difference scenario - reference, plus the
    total (contributions as in contributions_regional.csv, one group)."""
    c = contributions.set_index("scenario_id")
    diff = c.loc[scenarios, columns + ["total"]] - c.loc[reference, columns + ["total"]]
    return diff.rename_axis("scenario_id").reset_index()


# ---------------------------------------------------------------------------------------------------------------------
# Number registry: one row per reported number with its rounding rule
# ---------------------------------------------------------------------------------------------------------------------

# kind -> (unit, decimals in results_numbers.md, LaTeX form). probability: md as share with 2 decimals, text as
# percent with 1 decimal; share: a fraction shown as percent with 1 decimal.
KINDS = {
    "probability": ("-", 2),
    "share": ("%", 1),
    "share2": ("%", 2),
    "percent": ("%", 1),
    "pp": ("percentage points", 2),
    "utility": ("utility", 3),
    "coefficient": ("utility per unit", 2),
    "rank": ("rank", 0),
    "count": ("count", 0),
    "price": ("Rp./kWh", 2),
    "factor": ("-", 2),
    "small": ("-", 4),
    "year": ("year", 0),
    "level": ("%", None),
    "ratio": ("-", 1),
    "text": ("", None),
}


def _signed(text: str) -> str:
    """Negative numbers in math mode, so that LaTeX sets a minus sign."""
    return f"${text}$" if text.startswith("-") else text


def _round(value: float, decimals: int) -> str:
    text = f"{value:.{decimals}f}"
    return text[1:] if re.fullmatch(r"-0\.?0*", text) else text   # no "-0.0"


class Numbers:
    """Registry of the reported numbers (key -> value, kind, section, description, source)."""

    def __init__(self):
        self.rows = []

    def add(self, key: str, value, kind: str, section: str, description: str, source: str) -> None:
        if kind not in KINDS:
            raise ValueError(f"unknown kind {kind!r} of {key}")
        if any(r["key"] == key for r in self.rows):
            raise ValueError(f"duplicate number key {key}")
        if kind != "text" and (value is None or not np.isfinite(float(value))):
            raise ValueError(f"number {key} is not finite: {value!r}")
        self.rows.append({"key": key, "section": section, "description": description, "kind": kind,
                          "value": value if kind == "text" else float(value), "source": source})

    def table(self) -> pd.DataFrame:
        t = pd.DataFrame(self.rows)
        t["unit"] = t["kind"].map(lambda k: KINDS[k][0])
        t["rounded"] = [format_md(v, k) for v, k in zip(t["value"], t["kind"])]
        t["tex"] = [format_tex(v, k) for v, k in zip(t["value"], t["kind"])]
        return t[["section", "key", "description", "kind", "unit", "value", "rounded", "tex", "source"]]


def format_md(value, kind: str) -> str:
    if kind == "text":
        return str(value)
    decimals = KINDS[kind][1]
    if kind in ("share", "share2", "percent"):
        return f"{_round(100 * value if kind != 'percent' else value, decimals)} %"
    if kind in ("rank", "count"):
        return f"{int(round(value)):,}"
    if kind == "year":
        return str(int(value))
    if kind == "level":
        return f"{100 * value:g} %"
    return _round(value, decimals)


def format_tex(value, kind: str) -> str:
    """Form of the number in the LaTeX text: probabilities and shares as percent with 1 decimal (51.3\\,\\%),
    prices with \\,Rp./kWh, negative numbers with a math minus, thousands with {,}."""
    if kind == "text":
        return tex_text(str(value))
    if kind == "probability":
        return f"{_signed(_round(100 * value, 1))}\\,\\%"
    if kind in ("share", "share2", "percent"):
        return f"{_signed(_round(100 * value if kind != 'percent' else value, KINDS[kind][1]))}\\,\\%"
    if kind in ("rank", "count"):
        return f"{int(round(value)):,}".replace(",", "{,}")
    if kind == "year":
        return str(int(value))
    if kind == "level":
        return f"{100 * value:g}\\,\\%"
    if kind == "price":
        return f"{_signed(_round(value, 2))}\\,Rp./kWh"
    return _signed(_round(value, KINDS[kind][1]))


def tex_text(text: str) -> str:
    """Scenario and variant names in LaTeX: thin space before units (5\\,TWh), escaped %, en dash for minus."""
    text = re.sub(r"(\d) (TWh|Rp\./kWh|%)", r"\1\\,\2", text)
    return text.replace("%", "\\%").replace("−", "$-$")


# ---------------------------------------------------------------------------------------------------------------------
# Text template
# ---------------------------------------------------------------------------------------------------------------------

PLACEHOLDER = re.compile(r"<<([A-Za-z0-9_.\-]+)>>")


def render(template: str, numbers: pd.DataFrame) -> str:
    """Replaces every <<key>> of the template by the LaTeX form of the number; error naming unknown keys."""
    tex = dict(zip(numbers["key"], numbers["tex"]))
    unknown = sorted({k for k in PLACEHOLDER.findall(template) if k not in tex})
    if unknown:
        raise KeyError(f"unknown number keys in the template: {unknown}")
    return PLACEHOLDER.sub(lambda m: tex[m.group(1)], template)
