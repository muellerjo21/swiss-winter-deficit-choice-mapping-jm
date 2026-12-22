"""Sensitivity of the regional main analysis to the technology mapping (config report.ownership_sensitivity,
report.renewable_methane_sensitivity): per variant some technologies get another owner (attribute: ownership,
attributes.ownership) or another source category (attribute: source, attributes.source); the shares of that
attribute are recomputed per region from the capacities (load_data.compute_ownership_shares or
compute_technology_mix_shares), all other attributes stay as in the main analysis; utilities with the same posterior
draws (src/regional.py). Outputs per variant (prefix = rule name):
- <prefix>_attributes.csv: the recomputed shares per region and scenario;
- <prefix>_shares.csv: national choice shares among all scenarios (multinomial logit per draw and region,
  population-weighted, as choice_shares.csv of report_numbers), mean utility, rank and P(rank 1);
- <prefix>_regions.csv (options regions): in these regions the scenario of the options against the best other
  scenario of the region (posterior mean of the logistic choice probability, as fairness.csv);
- <prefix>_pairs.csv (options pairs): national share choosing A over B (population-weighted, as pairwise_regional);
- <prefix>_summary.csv: one row per variant."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(snakemake.scriptdir).parent / "src"))
from config import LANGUAGE_REGION_WEIGHTS, OWNERSHIP_MAPPING, TECH_SOURCE_MAPPING
from intervals import credible_interval
from load_data import SOURCE_CATEGORIES, compute_ownership_shares, compute_technology_mix_shares, load_scenario_capacity
from regional import load_regional_model, population_weights, region_coefficients, regional_utilities
from report import pairwise_choice
from utility import probability_rank1

ATTRIBUTES = {   # attribute -> (mapping of the main analysis, share function, recomputed columns)
    "ownership": (OWNERSHIP_MAPPING, compute_ownership_shares,
                  ["ownership_commercial", "ownership_community", "ownership_public"]),
    "source": (TECH_SOURCE_MAPPING, compute_technology_mix_shares, list(SOURCE_CATEGORIES)),
}


def mapping_of(base: dict, variant: dict) -> dict:
    """The mapping of the main analysis with the assignments of the variant; {all: value} sets every technology."""
    if "all" in variant:
        return {tech: variant["all"] for tech in base}
    unknown = set(variant) - set(base)
    if unknown:
        raise ValueError(f"technologies not in the mapping: {sorted(unknown)}")
    return {**base, **variant}


def share_table(capacity: dict, shares_of, mapping: dict, columns: list) -> pd.DataFrame:
    """Shares per scenario and region (0 instead of NaN, as regional._shares)."""
    rows = []
    for s, cap in capacity.items():
        for region, c in cap.groupby("canton"):
            shares = shares_of(c, mapping)
            rows.append({"scenario_id": s, "region": region,
                         **{k: 0.0 if pd.isna(shares[k]) else float(shares[k]) for k in columns}})
    return pd.DataFrame(rows)


if __name__ == "__main__":
    p = snakemake.params
    inp = snakemake.input
    o = p.options
    base_mapping, shares_of, columns = ATTRIBUTES[o["attribute"]]
    focus, regions, pairs = o["scenario"], o.get("regions", []), o.get("pairs", [])
    model = load_regional_model(inp.choice_model, p.mobile_share, LANGUAGE_REGION_WEIGHTS)
    weights = population_weights(pd.read_csv(inp.population).set_index("region")["population"], p.exclude)
    coefficients = region_coefficients(weights.index, p.coefficient_overrides)
    main = pd.read_csv(inp.attributes)
    capacity = {s: load_scenario_capacity(nc) for s, nc in zip(p.scenario_ids, inp.nc)}

    attr_rows, share_rows, region_rows, pair_rows, summary_rows = [], [], [], [], []
    for variant, spec in o["variants"].items():
        new = share_table(capacity, shares_of, mapping_of(base_mapping, spec), columns)
        if not spec:       # base: must reproduce the attributes of the main analysis
            check = main.merge(new, on=["scenario_id", "region"], suffixes=("", "_new"))
            diff = max((check[c] - check[f"{c}_new"]).abs().max() for c in columns)
            if len(check) != len(main) or diff > 1e-12:
                raise ValueError(f"base variant differs from regional_attributes.csv (max diff {diff})")
        attrs = main.drop(columns=columns).merge(new, on=["scenario_id", "region"], how="left")
        if attrs[columns].isna().any().any():
            raise ValueError(f"{variant}: regions without capacities")
        attr_rows.append(new.assign(variant=variant))
        u, samples, points, region_samples = regional_utilities(attrs, weights, coefficients, **model)
        u = u.set_index("scenario_id")
        ids = list(u.index)
        # national choice shares among all scenarios (as report_numbers, choice_shares.csv)
        per_draw = sum(weights[r] * np.exp(region_samples[r][ids].sub(region_samples[r][ids].max(axis=1), axis=0))
                       .pipe(lambda e: e.div(e.sum(axis=1), axis=0)) for r in weights.index)
        p1 = probability_rank1(samples["national"])
        rank = u["utility_national"].rank(ascending=False, method="first").astype(int)
        for s in ids:
            lo, hi = credible_interval(per_draw[s], p.credible_interval, p.interval_type)
            share_rows.append({"variant": variant, "scenario_id": s, "rank_national": rank[s],
                               "utility_national": u.loc[s, "utility_national"], "p_rank1_national": p1[s],
                               "share_mean": float(per_draw[s].mean()), "share_low": lo, "share_high": hi})
        summary = {"variant": variant, "rank1_national": rank.idxmin(), "focus_rank": rank[focus],
                   "focus_share_mean": float(per_draw[focus].mean()), "focus_p_rank1": p1[focus]}
        # focus scenario against the best other scenario of the region (as fairness.csv)
        for r in regions:
            best = points[r].drop(focus).idxmax()
            x = region_samples[r]
            pv = float(np.mean(1 / (1 + np.exp(-(x[focus] - x[best])))))
            region_rows.append({"variant": variant, "region": r, "scenario_id": focus, "best_other": best,
                                "rank": int(points[r].rank(ascending=False, method="first")[focus]),
                                "p_vs_best": pv})
            summary[f"p_vs_best_{r}"] = pv
            summary[f"best_other_{r}"] = best
        # national pairwise choice probabilities (as pairwise_regional)
        for a, b in pairs:
            pc = pairwise_choice(region_samples, weights, a, b, p.credible_interval, p.interval_type)
            pair_rows.append({"variant": variant, "scenario_1": a, "scenario_2": b, **pc})
            summary[f"p_{a}_vs_{b}"] = pc["p_mean"]
        summary_rows.append(summary)

    pd.concat(attr_rows, ignore_index=True)[["variant", "scenario_id", "region", *columns]].to_csv(
        snakemake.output.attributes, index=False)
    pd.DataFrame(share_rows).to_csv(snakemake.output.shares, index=False)
    if regions:
        pd.DataFrame(region_rows).to_csv(snakemake.output.regions, index=False)
    if pairs:
        pd.DataFrame(pair_rows).to_csv(snakemake.output.pairs, index=False)
    pd.DataFrame(summary_rows).to_csv(snakemake.output.summary, index=False)
