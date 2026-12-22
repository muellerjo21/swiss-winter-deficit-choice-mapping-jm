"""Numbers and tables of the results chapter (Sections 4.1-4.6 of the thesis), from the result files of the pipeline
and the posterior draws of the choice model:
- build/data/report/results_numbers.csv and .md: every number of the text with unit, rounding and source;
- build/data/report/tables/*.tex: booktabs tables (national ranking, regions, fairness, sensitivities);
- build/data/report/*.csv: the data of the report figures (rule report_figures).
Draw-based numbers (order of neighbouring ranks, tie groups, pairwise choice probabilities, coefficients and their
difference between the language groups) use the same functions as the regional main analysis (src/regional.py)."""
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(snakemake.scriptdir).parent / "src"))
from config import CANTON_LANGUAGE, LANGUAGE_GROUPS, LANGUAGE_REGION_WEIGHTS, SCENARIO_DISPLAY_NAMES
from intervals import credible_interval
import make_graphics
from make_graphics import CONTRIBUTION_GROUPS
from regional import load_regional_model, population_weights, region_coefficients, regional_utilities
from report import (Numbers, adjacent_pairs, coefficient_summary, contribution_differences, pairwise_choice,
                    tex_text, tie_group_spans, tie_groups)
from utility import load_attribute_scale, raw_attributes, to_real_units

p = snakemake.params
inp = snakemake.input
R = p.report
CI, CI_TYPE = p.credible_interval, p.interval_type
CI_LABEL = f"{100 * CI:g}\\,\\% HDI" if CI_TYPE == "hdi" else f"{100 * CI:g}\\,\\% interval"
YEAR = p.weather_year
REF = R["reference_scenario"]
GROUP_TAGS = {"national": "national", **{g: g.replace("-", "_") for g in LANGUAGE_GROUPS}}
OUT_DATA = Path(snakemake.output.data[0]).parent
SCRIPT = "scripts/report_numbers.py"


def slug(scenario: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", SCENARIO_DISPLAY_NAMES[scenario].lower()).strip("_")


def name(scenario: str) -> str:
    return SCENARIO_DISPLAY_NAMES[scenario]


def join_and(items) -> str:
    """'A, B and C' for lists in the text."""
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


N = Numbers()
S1, S2, S3, S4, S5, S6 = ("4.1 National ranking", "4.2 Drivers", "4.3 Language groups", "4.4 Regions",
                          "4.5 Weather years", "4.6 Sensitivities")

# ---------------------------------------------------------------------------------------------------------------------
# Posterior draws of the regional main analysis per weather year
# ---------------------------------------------------------------------------------------------------------------------
model = load_regional_model(inp.choice_model, p.mobile_share, LANGUAGE_REGION_WEIGHTS)
population = pd.read_csv(inp.population).set_index("region")["population"]
weights = population_weights(population, [] if p.ticino else ["TI"])
coefficients_of_region = region_coefficients(weights.index, {} if p.ticino is None else {"TI": p.ticino})
draws = {}
for year, path in zip(p.weather_years, inp.weather_attributes):
    u, samples, points, region_samples = regional_utilities(pd.read_csv(path), weights, coefficients_of_region, **model)
    draws[year] = (u.set_index("scenario_id"), samples, region_samples)
n_draws = len(draws[YEAR][1]["national"])

pairs_rows, tie_rows = [], []
for year, (u, samples, _) in draws.items():
    for group, tag in GROUP_TAGS.items():
        if year != YEAR and group != "national":
            continue
        pairs = adjacent_pairs(u[f"utility_{tag}"], samples[group])
        ties = tie_groups(pairs, R["tie_threshold"], R["tie_utility_tolerance"])
        pairs_rows.append(pairs.assign(weather_year=year, group=tag))
        tie_rows.append(ties.assign(weather_year=year, group=tag))
pairs_all = pd.concat(pairs_rows, ignore_index=True)
ties_all = pd.concat(tie_rows, ignore_index=True)
pairs_all.to_csv(OUT_DATA / "adjacent_pairs.csv", index=False)
ties_all.to_csv(OUT_DATA / "tie_groups.csv", index=False)


def ties_of(year, tag="national"):
    return ties_all[(ties_all["weather_year"] == year) & (ties_all["group"] == tag)]


def spans_text(year, tag="national") -> str:
    return ", ".join(f"{a}" if a == b else f"{a}--{b}" for a, b in tie_group_spans(ties_of(year, tag)))


for year in p.weather_years:
    for tag in ties_all.loc[ties_all["weather_year"] == year, "group"].unique():
        for g, members in ties_of(year, tag).groupby("tie_group"):
            N.add(f"ties{year}.{tag.lower()}.{g}", join_and(SCENARIO_DISPLAY_NAMES[s] for s in members["scenario_id"]),
                  "text", "Tie groups", f"members of tie group {g}, {tag}, {year} (rank order)",
                  "build/data/report/tie_groups.csv")
            lo, hi = int(members["rank"].min()), int(members["rank"].max())
            N.add(f"ties{year}.{tag.lower()}.{g}.ranks", f"{lo}" if lo == hi else f"{lo} to {hi}", "text", "Tie groups",
                  f"ranks of tie group {g}, {tag}, {year}", "build/data/report/tie_groups.csv")


# ---------------------------------------------------------------------------------------------------------------------
# 4.1 National ranking in the main weather year
# ---------------------------------------------------------------------------------------------------------------------
rk = pd.read_csv(inp.rankings).set_index("scenario_id")
src_rk = f"{inp.rankings} (rule regional_utility)"
hdi = [c for c in rk.columns if c.startswith("utility_national_") and c.endswith("_low")][0].rsplit("_", 1)[0]
national = rk.sort_values("rank_national")
N.add("ci", CI, "level", S1, "probability mass of the credible intervals", "config utility.credible_interval")
N.add("draws", n_draws, "count", S1, "posterior draws of the choice model", inp.choice_model)
for y in p.weather_years:
    N.add(f"wy{y}.year", y, "year", S5, "weather year", "config sensitivity.weather_years")
N.add("year", YEAR, "year", S1, "weather year of the main analysis", "config weather_year")
N.add("n_scenarios", len(national), "count", S1, f"scenarios in {YEAR}", src_rk)
ties_main = ties_of(YEAR).set_index("scenario_id")["tie_group"]
for s, r in national.iterrows():
    k = f"nat.{slug(s)}"
    N.add(f"{k}.rank", r["rank_national"], "rank", S1, f"rank of {name(s)}, Switzerland", src_rk)
    N.add(f"{k}.u", r["utility_national"], "utility", S1, f"mean utility of {name(s)}", src_rk)
    N.add(f"{k}.u_low", r[f"{hdi}_low"], "utility", S1, f"lower end of the HDI of {name(s)}", src_rk)
    N.add(f"{k}.u_high", r[f"{hdi}_high"], "utility", S1, f"upper end of the HDI of {name(s)}", src_rk)
    N.add(f"{k}.p1", r["p_rank1_national"], "probability", S1, f"P(rank 1) of {name(s)}", src_rk)
    N.add(f"{k}.tie", ties_main[s], "count", S1, f"tie group of {name(s)}", "build/data/report/tie_groups.csv")
src_pairs = f"build/data/report/adjacent_pairs.csv ({SCRIPT}, draws of {inp.choice_model})"
pairs_main = pairs_all[(pairs_all["weather_year"] == YEAR) & (pairs_all["group"] == "national")]
for _, r in pairs_main.iterrows():
    k = f"adj.{int(r['rank_a'])}"
    N.add(f"{k}.du", r["utility_diff"], "utility", S1,
          f"utility difference rank {int(r['rank_a'])} - rank {int(r['rank_a']) + 1}", src_pairs)
    N.add(f"{k}.p_order", r["p_a_higher_utility"], "probability", S1,
          f"share of draws with rank {int(r['rank_a'])} above rank {int(r['rank_a']) + 1}", src_pairs)
N.add("nat.tie_groups", spans_text(YEAR), "text", S1, f"tie groups (ranks) {YEAR}, Switzerland",
      "build/data/report/tie_groups.csv")
N.add("nat.n_tie_groups", ties_main.max(), "count", S1, f"number of tie groups {YEAR}", "build/data/report/tie_groups.csv")
N.add("nat.n_tie_groups_below", ties_main.max() - 1, "count", S1, "tie groups below the group of rank 1",
      "build/data/report/tie_groups.csv")
N.add("tie_threshold", R["tie_threshold"], "level", S1, "tie threshold (share of draws)", "config report.tie_threshold")
# a group of tied ranks: spread of the mean utilities
for g, members in ties_main.groupby(ties_main):
    if len(members) > 1:
        u_g = rk.loc[members.index, "utility_national"]
        N.add(f"nat.tie{g}.spread", u_g.max() - u_g.min(), "utility", S1,
              f"spread of the mean utilities in tie group {g}", src_rk)
last = national.index[-1]
N.add("nat.gap_last", national["utility_national"].iloc[-2] - national["utility_national"].iloc[-1], "utility", S1,
      "utility difference between the last two ranks", src_rk)

matrix = pd.read_csv(inp.pairwise_matrix)
src_pw = f"{inp.pairwise_matrix} (rule pairwise_regional)"
pair_rows = []
for s in R["pairwise_scenarios"]:
    m = matrix[(matrix["scenario_1"] == REF) & (matrix["scenario_2"] == s)].iloc[0]
    k = f"pw.{slug(REF)}.{slug(s)}"
    N.add(f"{k}.p", m["p_mean"], "probability", S1, f"share choosing {name(REF)} over {name(s)}, {YEAR}", src_pw)
    N.add(f"{k}.low", m["p_low"], "probability", S1, f"lower end of the HDI, {name(REF)} over {name(s)}", src_pw)
    N.add(f"{k}.high", m["p_high"], "probability", S1, f"upper end of the HDI, {name(REF)} over {name(s)}", src_pw)

# utility and choice probability against the base scenario (figure utility_logit): utility difference per draw and
# population-weighted pairwise choice probability of every scenario over the base scenario
base_logit = R["logit_base_scenario"]
u_main, samples_main, region_samples_main = draws[YEAR]
nat_draws = samples_main["national"]
logit_rows = []
for s in u_main.index:
    d = nat_draws[s] - nat_draws[base_logit]
    low, high = credible_interval(d, CI, CI_TYPE)
    pc = pairwise_choice(region_samples_main, weights, s, base_logit, CI, CI_TYPE)
    logit_rows.append({"scenario_id": s, "du_mean": float(d.mean()), "du_low": low, "du_high": high, **pc})
logit = pd.DataFrame(logit_rows)
logit.to_csv(OUT_DATA / "utility_logit.csv", index=False)
src_logit = f"build/data/report/utility_logit.csv ({SCRIPT}, draws of {inp.choice_model})"
others = logit[logit["scenario_id"] != base_logit]
N.add("logit.base", name(base_logit), "text", S1, "base scenario of the utility figure", "config report.logit_base_scenario")
for tag, fn in (("min", "idxmin"), ("max", "idxmax")):
    r = others.loc[getattr(others["du_mean"], fn)()]
    N.add(f"logit.{tag}.name", name(r["scenario_id"]), "text", S1, f"scenario with the {tag} utility difference", src_logit)
    N.add(f"logit.{tag}.du", r["du_mean"], "utility", S1, f"its utility difference to {name(base_logit)}", src_logit)
    N.add(f"logit.{tag}.p", r["p_mean"], "probability", S1, f"its share chosen over {name(base_logit)}", src_logit)
N.add("logit.ref.du", logit.set_index("scenario_id").loc[REF, "du_mean"], "utility", S1,
      f"utility difference {name(REF)} - {name(base_logit)}", src_logit)
N.add("logit.ref.p", logit.set_index("scenario_id").loc[REF, "p_mean"], "probability", S1,
      f"share choosing {name(REF)} over {name(base_logit)}", src_logit)

# Choice shares if citizens chose among all scenarios at once (multinomial logit, figures national ranking and
# language groups (a)): per draw and region P(i) = exp(U_i) / sum_j exp(U_j) without respondent intercept,
# population-weighted over the regions of the group (Switzerland, DE-CH, FR-CH as the utilities of regional_utilities),
# then mean and HDI over the draws
share_rows = []
ids = list(u_main.index)
region_shares = {r: np.exp(region_samples_main[r][ids].sub(region_samples_main[r][ids].max(axis=1), axis=0))
                 .pipe(lambda e: e.div(e.sum(axis=1), axis=0)) for r in weights.index}
share_groups = {"national": list(weights.index),
                **{g: [r for r in weights.index if CANTON_LANGUAGE.get(r) == g] for g in LANGUAGE_GROUPS}}
src_cs = f"build/data/report/choice_shares.csv ({SCRIPT}, draws of {inp.choice_model})"
for group, members in share_groups.items():
    w = weights[members] / weights[members].sum()
    per_draw = sum(w[r] * region_shares[r] for r in members)
    for s in ids:
        lo_, hi_ = credible_interval(per_draw[s], CI, CI_TYPE)
        share_rows.append({"group": group, "scenario_id": s, "n_scenarios": len(ids),
                           "share_mean": float(per_draw[s].mean()), "share_low": lo_, "share_high": hi_})
        k = f"cs.{GROUP_TAGS[group].lower()}.{slug(s)}"
        N.add(k, per_draw[s].mean(), "percent", S1, f"choice share of {name(s)} among all scenarios, {group}", src_cs)
        N.add(f"{k}.low", lo_, "percent", S1, f"lower end of the HDI of the choice share of {name(s)}, {group}", src_cs)
        N.add(f"{k}.high", hi_, "percent", S1, f"upper end of the HDI of the choice share of {name(s)}, {group}", src_cs)
N.add("cs.equal", 1 / len(ids), "percent", S1, "equal choice share 1/n of all scenarios", src_cs)
pd.DataFrame(share_rows).to_csv(OUT_DATA / "choice_shares.csv", index=False)

# ---------------------------------------------------------------------------------------------------------------------
# 4.2 Drivers: attribute contributions to the utility difference to the reference scenario
# ---------------------------------------------------------------------------------------------------------------------
contrib = pd.read_csv(inp.contributions)
groups_cols = [label for label, _ in CONTRIBUTION_GROUPS]
nat_contrib = contrib[contrib["group"] == "national"]
drivers = contribution_differences(nat_contrib, REF, R["driver_scenarios"], groups_cols)
drivers.to_csv(OUT_DATA / "drivers.csv", index=False)
# stacked driver figures: contributions of report.stacked_drivers.groups to U(scenario) - U(reference) of all other
# scenarios, Switzerland, DE-CH and FR-CH (posterior-mean coefficients, as fig3)
stack_groups = [(g["label"], g["terms"]) for g in R["stacked_drivers"]["groups"]]
stack_labels = [label for label, _ in stack_groups]
stacked = make_graphics.regional_contributions(
    pd.read_csv(inp.weather_attributes[p.weather_years.index(YEAR)]), weights, inp.choice_model, p.mobile_share,
    coefficients_of_region, stack_groups)
stack_rows = []
for group, c in stacked.items():
    d = c.sub(c.loc[REF], axis=1).drop(index=REF)
    stack_rows.append(d.assign(total=d.sum(axis=1), group=group).rename_axis("scenario_id").reset_index())
pd.concat(stack_rows, ignore_index=True)[["group", "scenario_id", *stack_labels, "total"]].to_csv(
    OUT_DATA / "drivers_stacked.csv", index=False)
# one region (report.region_comparison): contributions to U(first) - U(second) with the coefficients of the region,
# checked against the utilities of the regional analysis
rc = R["region_comparison"]
rc_region, (rc_a, rc_b) = rc["region"], rc["scenarios"]
rc_attrs = pd.read_csv(inp.weather_attributes[p.weather_years.index(YEAR)])
rc_attrs = rc_attrs[rc_attrs["region"] == rc_region]
rc_c = make_graphics.compute_contributions(rc_attrs, coefficients_of_region[rc_region], load_attribute_scale(
    inp.choice_model), inp.choice_model, p.mobile_share, stack_groups)
rc_u = pd.read_csv(inp.region_rankings).set_index(["region", "scenario_id"])["utility"]
rc_diff = rc_c.loc[rc_a] - rc_c.loc[rc_b]
if abs(rc_diff.sum() - (rc_u[(rc_region, rc_a)] - rc_u[(rc_region, rc_b)])) > 1e-9:
    raise ValueError(f"contributions in {rc_region} do not add up to the utility difference")
rc_land = rc_attrs.set_index("scenario_id")["relative_land"]
pd.DataFrame({"region": rc_region, "label": [*stack_labels, "total"],
              "contribution_first": [*rc_c.loc[rc_a], rc_c.loc[rc_a].sum()],
              "contribution_second": [*rc_c.loc[rc_b], rc_c.loc[rc_b].sum()],
              "difference": [*rc_diff, rc_diff.sum()], "first": rc_a, "second": rc_b,
              "land_share_first": rc_land[rc_a], "land_share_second": rc_land[rc_b]}).to_csv(
    OUT_DATA / "region_drivers.csv", index=False)
N.add("drv.n", len(drivers), "count", S2, f"scenarios compared with {name(REF)} in the driver figure",
      "config report.driver_scenarios")
src_c = f"{inp.contributions} (rule make_plots_regional)"
col_key = {label: re.sub(r"[^a-z0-9]+", "_", label.split(" (")[0].lower()).strip("_") for label in groups_cols}
for _, r in drivers.iterrows():
    s = r["scenario_id"]
    for col in groups_cols + ["total"]:
        N.add(f"drv.{slug(s)}.{col_key.get(col, col)}", r[col], "utility", S2,
              f"{col}: contribution to U({name(s)}) - U({name(REF)})", src_c)
c_idx = nat_contrib.set_index("scenario_id")
for s in [REF, *R["driver_scenarios"]]:
    for col in ("Cost", "Import"):
        N.add(f"ctr.{slug(s)}.{col.lower()}", c_idx.loc[s, col], "utility", S2,
              f"{col} contribution to the utility of {name(s)}", src_c)
own = c_idx["Ownership"]
N.add("ctr.ownership_min", own.min(), "utility", S2, "smallest ownership contribution (all scenarios)", src_c)
N.add("ctr.ownership_max", own.max(), "utility", S2, "largest ownership contribution (all scenarios)", src_c)

summ = pd.read_csv(inp.scenario_summary[p.weather_years.index(YEAR)]).set_index("scenario_id")
src_sum = f"{inp.scenario_summary[p.weather_years.index(YEAR)]} (rule weather_year_rankings)"
fe = pd.read_csv(inp.final_energy).set_index("scenario_id")
src_fe = f"{inp.final_energy} (rule cost_groups)"
base = summ["mellot_cost_change_pct"].eq(0).idxmax()  # reference of Mellot et al. Table 3 (EP2050+)
cost_change = 100 * (fe["cost_total"] / fe.loc[base, "cost_total"] - 1)
cost_price = pd.DataFrame({"cost_change_pct": cost_change, "price_change_pct": 100 * summ["price_change"],
                           "mellot_cost_change_pct": summ["mellot_cost_change_pct"],
                           "final_energy_twh": fe["final_energy_gwh"] / 1000,
                           "rank_national": rk["rank_national"]}).rename_axis("scenario_id").reset_index()
cost_price.to_csv(OUT_DATA / "cost_price.csv", index=False)
# absolute annual system cost C of the Swiss locations (cost_total of the price formula, MEUR; currency year not
# stated in the result files, Mellot et al. take most costs in EUR 2015) in bn EUR and bn CHF with the EUR/CHF rate of
# the price formula, difference to EP2050+; check against Mellot et al., Table 3
eur_chf = json.loads(Path(inp.eur_chf).read_text())["eur_to_chf"]
system_costs = pd.DataFrame({
    "scenario": [name(s) for s in fe.index], "cost_bn_eur": fe["cost_total"] / 1000,
    "cost_bn_chf": fe["cost_total"] / 1000 * eur_chf, "diff_bn_chf": (fe["cost_total"] - fe.loc[base, "cost_total"]) / 1000
    * eur_chf, "cost_change_pct": cost_change, "mellot_cost_change_pct": summ["mellot_cost_change_pct"].reindex(fe.index),
    "eur_to_chf": eur_chf}, index=fe.index).rename_axis("scenario_id").loc[list(national.index)]
deviation = (system_costs["cost_change_pct"] - system_costs["mellot_cost_change_pct"]).abs().max()
if deviation >= 0.05:                                       # Table 3 is rounded to one decimal
    raise ValueError(f"system cost changes differ from Mellot et al., Table 3, by up to {deviation:.2f} pp")
system_costs.reset_index().to_csv(OUT_DATA / "system_costs.csv", index=False)
for s in summ.index:
    k = f"attr.{slug(s)}"
    N.add(f"{k}.price", summ.loc[s, "price_change"], "share", S2, f"price change of {name(s)}", src_sum)
    N.add(f"{k}.import", summ.loc[s, "import_share"], "share", S2, f"import share of {name(s)}", src_sum)
    N.add(f"{k}.land", summ.loc[s, "relative_land"], "share", S2, f"land share (national) of {name(s)}", src_sum)
    N.add(f"{k}.gas", summ.loc[s, "source_gas"], "share", S2, f"gas share of capacity (national) of {name(s)}", src_sum)
    N.add(f"{k}.cost_change", cost_change[s] / 100, "share", S2,
          f"system cost change of {name(s)} vs. {name(base)}, computed from the result files", src_fe)
for s in R["driver_scenarios"]:
    if s != base:
        N.add(f"attr.{slug(s)}.land_ratio", summ.loc[s, "relative_land"] / summ.loc[base, "relative_land"], "ratio", S2,
              f"land share of {name(s)} / land share of {name(base)}", src_sum)
mellot = cost_price.dropna(subset=["mellot_cost_change_pct"])
N.add("cost.max_dev_mellot", (mellot["cost_change_pct"] - mellot["mellot_cost_change_pct"]).abs().max(), "pp", S2,
      "largest deviation of the computed cost change from Mellot et al. Table 3 (percentage points)", src_fe)
fit = np.polyfit(cost_price["cost_change_pct"], cost_price["price_change_pct"], 1)
corr = np.corrcoef(cost_price["cost_change_pct"], cost_price["price_change_pct"])[0, 1]
N.add("cost.price_slope", fit[0], "factor", S2, "slope of price change over cost change (percentage points per point)",
      f"build/data/report/cost_price.csv ({SCRIPT})")
N.add("cost.price_corr", corr, "factor", S2, "correlation of cost change and price change, all scenarios",
      f"build/data/report/cost_price.csv ({SCRIPT})")
N.add("cost.price_min", cost_price["price_change_pct"].min() / 100, "share", S2, "lowest price change", src_sum)
N.add("cost.price_max", cost_price["price_change_pct"].max() / 100, "share", S2, "highest price change", src_sum)
by_cost = cost_price.dropna(subset=["mellot_cost_change_pct"]).sort_values("cost_change_pct")
N.add("cost.cheapest", name(by_cost["scenario_id"].iloc[0]), "text", S2, "cheapest scenario (computed cost change)", src_fe)
N.add("cost.second_cheapest", name(by_cost["scenario_id"].iloc[1]), "text", S2, "second cheapest scenario", src_fe)
N.add("cost.most_expensive", name(cost_price.sort_values("cost_change_pct")["scenario_id"].iloc[-1]), "text", S2,
      "most expensive scenario (computed cost change, all scenarios)", src_fe)
N.add("cost.ref_cost_rank", int((cost_price["cost_change_pct"] < cost_change[REF]).sum()) + 1, "rank", S2,
      f"cost rank of {name(REF)} (1 = cheapest, all scenarios)", src_fe)

# ---------------------------------------------------------------------------------------------------------------------
# 4.3 Language groups
# ---------------------------------------------------------------------------------------------------------------------
terms = list(R["attribute_names"])  # all model attributes
coef = coefficient_summary(model["betas_samples"], model["scale"], terms, tuple(LANGUAGE_GROUPS), CI, CI_TYPE)
coef.to_csv(OUT_DATA / "coefficients.csv", index=False)
# all draws of the part-worths (model coefficients per survey unit) of DE-CH and FR-CH (slide coefficient_density)
pd.concat([pd.DataFrame({t: np.asarray(model["betas_samples"][g][t]) for t in terms}).assign(group=g)
           .rename_axis("draw").reset_index() for g in LANGUAGE_GROUPS], ignore_index=True)[
    ["group", "draw", *terms]].to_csv(OUT_DATA / "coefficient_draws.csv", index=False)
src_coef = f"build/data/report/coefficients.csv ({SCRIPT}, draws of {inp.choice_model})"
for _, r in coef.iterrows():
    k = f"coef.{r['attribute']}.{r['group'].replace('-', '_')}"
    label = f"coefficient {R['attribute_names'][r['attribute']]} ({r['group']}, real units)"
    N.add(f"{k}", r["mean"], "coefficient", S3, label + ", mean", src_coef)
    N.add(f"{k}.low", r["low"], "coefficient", S3, label + ", lower end of the HDI", src_coef)
    N.add(f"{k}.high", r["high"], "coefficient", S3, label + ", upper end of the HDI", src_coef)
diff = coef[coef["group"] == "difference"]
clear = diff[diff["excludes_zero"]]
N.add("coef.n_clear", len(clear), "count", S3, "attributes whose DE-CH - FR-CH difference has an HDI without 0", src_coef)
N.add("coef.clear_list", join_and(R["attribute_names"][a] for a in clear["attribute"]), "text", S3,
      "these attributes", src_coef)
N.add("coef.n_attributes", len(diff), "count", S3, "attributes of the choice model", src_coef)
N.add("coef.n_not_clear", len(diff) - len(clear), "count", S3, "attributes whose difference has an HDI with 0", src_coef)
N.add("coef.cost_ratio", coef.query("attribute == 'cost' and group == @LANGUAGE_GROUPS[0]")["mean"].iloc[0]
      / coef.query("attribute == 'cost' and group == @LANGUAGE_GROUPS[1]")["mean"].iloc[0], "ratio", S3,
      "price coefficient DE-CH / FR-CH", src_coef)
for g in LANGUAGE_GROUPS:
    tag = GROUP_TAGS[g]
    for s, r in rk.sort_values(f"rank_{tag}").iterrows():
        k = f"{tag.lower()}.{slug(s)}"
        N.add(f"{k}.rank", r[f"rank_{tag}"], "rank", S3, f"rank of {name(s)} in {g}", src_rk)
        N.add(f"{k}.u", r[f"utility_{tag}"], "utility", S3, f"mean utility of {name(s)} in {g}", src_rk)
        N.add(f"{k}.p1", r[f"p_rank1_{tag}"], "probability", S3, f"P(rank 1) of {name(s)} in {g}", src_rk)
    N.add(f"{tag.lower()}.tie_groups", spans_text(YEAR, tag), "text", S3, f"tie groups (ranks) {YEAR}, {g}",
          "build/data/report/tie_groups.csv")
    gp = pairs_all[(pairs_all["weather_year"] == YEAR) & (pairs_all["group"] == tag)].iloc[0]
    N.add(f"{tag.lower()}.p_order_1_2", gp["p_a_higher_utility"], "probability", S3,
          f"share of draws with rank 1 above rank 2 in {g}", src_pairs)
tg = {tag: ties_of(YEAR, GROUP_TAGS[g]) for g, tag in ((g, GROUP_TAGS[g]) for g in LANGUAGE_GROUPS)}
de_t, fr_t = (tg[GROUP_TAGS[g]] for g in LANGUAGE_GROUPS)
for g_no, label in ((2, "second"), (de_t["tie_group"].max(), "last")):
    de_m = set(de_t.loc[de_t["tie_group"] == g_no, "scenario_id"])
    fr_m = set(fr_t.loc[fr_t["tie_group"] == (2 if label == "second" else fr_t["tie_group"].max()), "scenario_id"])
    N.add(f"lang.{label}_group_common", len(de_m & fr_m), "count", S3,
          f"scenarios in the {label} tie group of both DE-CH and FR-CH", "build/data/report/tie_groups.csv")
    N.add(f"lang.{label}_group_size", max(len(de_m), len(fr_m)), "count", S3,
          f"size of the larger {label} tie group of DE-CH and FR-CH", "build/data/report/tie_groups.csv")
rank_diff = (rk[f"rank_{GROUP_TAGS[LANGUAGE_GROUPS[0]]}"] - rk[f"rank_{GROUP_TAGS[LANGUAGE_GROUPS[1]]}"]).abs()
N.add("lang.max_rank_diff", rank_diff.max(), "count", S3, "largest rank difference DE-CH vs FR-CH", src_rk)
N.add("lang.n_same_rank", int((rank_diff == 0).sum()), "count", S3, "scenarios with the same rank in DE-CH and FR-CH",
      src_rk)

# ---------------------------------------------------------------------------------------------------------------------
# 4.4 Regions
# ---------------------------------------------------------------------------------------------------------------------
reg = pd.read_csv(inp.region_rankings)
src_reg = f"{inp.region_rankings} (rule regional_utility)"
first = reg[reg["rank"] == 1].copy()
choice_map = pd.read_csv(inp.choice_map).set_index("region")
src_map = f"{inp.choice_map} (rule pairwise_regional)"
first["name"] = first["region"].map(R["region_names"])
first["population_share"] = first["weight"]
first["p_map"] = first["region"].map(choice_map["p_mean"])
first["p_map_low"] = first["region"].map(choice_map["p_low"])
first["p_map_high"] = first["region"].map(choice_map["p_high"])
first.to_csv(OUT_DATA / "regions.csv", index=False)
N.add("reg.n_regions", len(first), "count", S4, "regions", src_reg)
share = pd.read_csv(inp.rank1_share).set_index("scenario_id")["population_share_rank1"]
src_share = f"{inp.rank1_share} (rule regional_utility)"
for s, g in first.groupby("scenario_id"):
    k = f"reg.{slug(s)}"
    N.add(f"{k}.n", len(g), "count", S4, f"regions with {name(s)} on rank 1", src_reg)
    N.add(f"{k}.pop", share[s], "share", S4, f"population share of the regions with {name(s)} on rank 1", src_share)
    N.add(f"{k}.regions", join_and(sorted(g["name"])), "text", S4, f"regions with {name(s)} on rank 1", src_reg)
ref_regions = first[first["scenario_id"] == REF]
N.add("reg.high", R["high_probability"], "level", S4, "threshold of a near-certain rank 1",
      "config report.high_probability")
N.add("reg.ref.n_above", int((ref_regions["p_rank1"] > R["high_probability"]).sum()), "count", S4,
      f"regions with {name(REF)} on rank 1 and P(rank 1) above report.high_probability", src_reg)
for i, (_, r) in enumerate(ref_regions.sort_values("p_rank1").head(2).iterrows(), start=1):
    N.add(f"reg.ref.lowest{i}.name", r["name"], "text", S4, f"region with the {i}. lowest P(rank 1) of {name(REF)}",
          src_reg)
    N.add(f"reg.ref.lowest{i}.p1", r["p_rank1"], "probability", S4, "its P(rank 1)", src_reg)
for i, (_, r) in enumerate(first.sort_values("p_rank1").head(2).iterrows(), start=1):
    N.add(f"reg.lowest{i}.name", r["name"], "text", S4, f"region with the {i}. lowest P(rank 1) of its rank 1", src_reg)
    N.add(f"reg.lowest{i}.rank1", name(r["scenario_id"]), "text", S4, "its rank-1 scenario", src_reg)
    N.add(f"reg.lowest{i}.p1", r["p_rank1"], "probability", S4, "its P(rank 1)", src_reg)
others = first[first["scenario_id"] != REF]
N.add("reg.n_uncertain", int((first["p_rank1"] < R["tie_threshold"]).sum()), "count", S4,
      "regions whose rank-1 scenario has P(rank 1) below the tie threshold", src_reg)
N.add("reg.n_other", len(others), "count", S4, f"regions with another scenario than {name(REF)} on rank 1", src_reg)
N.add("reg.pop_other", others["weight"].sum(), "share", S4, "population share of these regions", src_reg)
for _, r in first.iterrows():
    k = f"reg.{r['region'].lower()}"
    N.add(f"{k}.rank1", name(r["scenario_id"]), "text", S4, f"rank 1 in {r['name']}", src_reg)
    N.add(f"{k}.p1", r["p_rank1"], "probability", S4, f"P(rank 1) in {r['name']}", src_reg)
    N.add(f"{k}.pop", r["weight"], "share", S4, f"population share of {r['name']}", src_reg)
    N.add(f"{k}.p_map", r["p_map"], "probability", S4,
          f"share choosing {name(R['map_pair'][0])} over {name(R['map_pair'][1])} in {r['name']}", src_map)
lo, hi = choice_map["p_mean"].idxmin(), choice_map["p_mean"].idxmax()
for tag, region in (("min", lo), ("max", hi)):
    N.add(f"map.{tag}.region", R["region_names"][region], "text", S4, f"region with the {tag} share", src_map)
    for col in ("p_mean", "p_low", "p_high"):
        N.add(f"map.{tag}.{col}", choice_map.loc[region, col], "probability", S4,
              f"{col} of {name(R['map_pair'][0])} over {name(R['map_pair'][1])} in {R['region_names'][region]}", src_map)
below = choice_map[choice_map["p_high"] < 0.5]
N.add("map.n_below_half", len(below), "count", S4, "regions whose whole HDI is below 50 %", src_map)
N.add("map.n_mean_below_half", int((choice_map["p_mean"] < 0.5).sum()), "count", S4,
      "regions with a mean share below 50 %", src_map)
N.add("map.max_aggregation_diff", matrix["abs_diff_aggregation"].max(), "small", S4,
      "largest difference between averaging choice probabilities and averaging utilities over the regions (all pairs)",
      src_pw)

# focus region: utility decomposition with the posterior-mean coefficients of its coefficient group
fr = R["focus_region"]
fr_name = R["region_names"][fr]
ra = pd.read_csv(inp.weather_attributes[p.weather_years.index(YEAR)])
ra = ra[ra["region"] == fr].set_index("scenario_id")
coef_group = coefficients_of_region[fr]
beta = pd.Series(to_real_units(model["betas_mean"][coef_group].set_index("attribute")["beta_mean"], model["scale"],
                               terms))
decomp = pd.DataFrame({s: {label: (raw_attributes(ra.loc[s]) * beta)[t].sum() for label, t in CONTRIBUTION_GROUPS}
                       for s in ra.index}).T
decomp["total"] = decomp.sum(axis=1)
reg_fr = reg[reg["region"] == fr].set_index("scenario_id")
if (decomp["total"] - reg_fr["utility"]).abs().max() > 1e-9:
    raise ValueError(f"decomposition of {fr} does not add up to its utility")
decomp.rename_axis("scenario_id").reset_index().to_csv(OUT_DATA / "focus_region.csv", index=False)
src_fr = f"build/data/report/focus_region.csv ({SCRIPT}: {inp.weather_attributes[p.weather_years.index(YEAR)]} x " \
         f"posterior-mean coefficients of {coef_group})"
winner = reg_fr["rank"].idxmin()
N.add("fr.name", fr_name, "text", S4, "focus region", "config report.focus_region")
N.add("fr.rank1", name(winner), "text", S4, f"rank 1 in {fr_name}", src_reg)
second = reg_fr["rank"].sort_values().index[1]
N.add("fr.rank2", name(second), "text", S4, f"rank 2 in {fr_name}", src_reg)
N.add("fr.rank2_p1", reg_fr.loc[second, "p_rank1"], "probability", S4, f"P(rank 1) of {name(second)} in {fr_name}",
      src_reg)
N.add("fr.p1", reg_fr.loc[winner, "p_rank1"], "probability", S4, f"P(rank 1) of {name(winner)} in {fr_name}", src_reg)
N.add("fr.ref_rank", reg_fr.loc[REF, "rank"], "rank", S4, f"rank of {name(REF)} in {fr_name}", src_reg)
N.add("fr.ref_p1", reg_fr.loc[REF, "p_rank1"], "probability", S4, f"P(rank 1) of {name(REF)} in {fr_name}", src_reg)
d = decomp.loc[REF] - decomp.loc[winner]
for col in groups_cols + ["total"]:
    N.add(f"fr.diff.{col_key.get(col, col)}", d[col], "utility", S4,
          f"{col}: contribution to U({name(REF)}) - U({name(winner)}) in {fr_name}", src_fr)
for s in (REF, winner):
    N.add(f"fr.{slug(s)}.gas", ra.loc[s, "source_gas"], "share", S4, f"gas share of capacity of {name(s)} in {fr_name}",
          f"{inp.weather_attributes[p.weather_years.index(YEAR)]} (rule regional_attributes)")
    N.add(f"fr.{slug(s)}.land", ra.loc[s, "relative_land"], "share", S4, f"land share of {name(s)} in {fr_name}",
          f"{inp.weather_attributes[p.weather_years.index(YEAR)]} (rule regional_attributes)")

# ---------------------------------------------------------------------------------------------------------------------
# 4.5 Fairness: regions that host the plants, worst case over the regions (maximin), population-weighted check
# ---------------------------------------------------------------------------------------------------------------------
S7 = "4.5 Fairness"
expo = pd.read_csv(inp.exposure)
src_expo = f"{inp.exposure} (rule report_scenario_data)"
ag = R["affected_group"]
host = expo[(expo["scenario_id"] == REF) & (expo["group"] == ag)
            & (expo["capacity_gw"] >= R["exposure_min_capacity_gw"])]
host = host.sort_values("land_share", ascending=False)
affected = list(host["region"])
N.add("fair.n_affected", len(affected), "count", S7, f"regions with {ag} plants in {name(REF)}", src_expo)
N.add("fair.affected", join_and(R["region_names"][r] for r in affected), "text", S7,
      f"these regions, by land share of {ag}", src_expo)
N.add("fair.total_capacity", expo[(expo["scenario_id"] == REF) & (expo["group"] == ag)]["capacity_gw"].sum(), "factor",
      S7, f"{ag} capacity in Switzerland, {name(REF)} (GW)", src_expo)
for g, techs in expo.groupby("group"):
    N.add(f"fair.max_capacity.{g}", techs["capacity_gw"].max(), "factor", S7,
          f"largest capacity of {g} in one region, all scenarios (GW)", src_expo)
reg_idx = reg.set_index(["region", "scenario_id"])
top_group = list(ties_main[ties_main == 2].index)          # tie group following rank 1, national
N.add("fair.top_group", join_and(name(s) for s in top_group), "text", S7, "scenarios of the second national tie group",
      "build/data/report/tie_groups.csv")


def p_choice(region, a, b) -> float:
    """Posterior mean of logistic(u_a - u_b) in one region."""
    x = region_samples_main[region]
    return float(np.mean(1 / (1 + np.exp(-(x[a] - x[b])))))


for i, r in enumerate(affected, start=1):
    rn = R["region_names"][r]
    e = expo[(expo["scenario_id"] == REF) & (expo["region"] == r)].set_index("group")
    k = f"fair.a{i}"
    N.add(f"{k}.name", rn, "text", S7, f"{i}. affected region", src_expo)
    N.add(f"{k}.capacity", e.loc[ag, "capacity_gw"], "factor", S7, f"{ag} capacity in {rn}, {name(REF)} (GW)", src_expo)
    N.add(f"{k}.land", e.loc[ag, "land_share"], "share2", S7, f"land share of {ag} in {rn}, {name(REF)} (2 decimals: "
          "small shares)", src_expo)
    winner = reg_idx.loc[r]["rank"].idxmin()
    N.add(f"{k}.rank1", name(winner), "text", S7, f"rank 1 in {rn}", src_reg)
    N.add(f"{k}.rank1_p1", reg_idx.loc[(r, winner), "p_rank1"], "probability", S7, f"its P(rank 1) in {rn}", src_reg)
    N.add(f"{k}.ref_rank", reg_idx.loc[(r, REF), "rank"], "rank", S7, f"rank of {name(REF)} in {rn}", src_reg)
    ps = {s: p_choice(r, REF, s) for s in top_group}
    for s, v in ps.items():
        N.add(f"{k}.p.{slug(s)}", v, "probability", S7, f"share choosing {name(REF)} over {name(s)} in {rn}", src_pairs)
    N.add(f"{k}.p_min", min(ps.values()), "probability", S7,
          f"lowest share choosing {name(REF)} over a scenario of the second tie group in {rn}", src_pairs)
    N.add(f"{k}.p_max", max(ps.values()), "probability", S7,
          f"highest share choosing {name(REF)} over a scenario of the second tie group in {rn}", src_pairs)
N.add("fair.n_affected_ref_first", sum(reg_idx.loc[(r, REF), "rank"] == 1 for r in affected), "count", S7,
      f"affected regions with {name(REF)} on rank 1", src_reg)

# maximin over the regions: worst rank and lowest share against the best other scenario of each region
rows = []
for r in weights.index:
    u_r = reg_idx.loc[r]["utility"]
    for s in u_r.index:
        best = u_r.drop(s).idxmax()
        rows.append({"region": r, "scenario_id": s, "rank": int(reg_idx.loc[(r, s), "rank"]), "best_other": best,
                     "p_vs_best": p_choice(r, s, best), "weight": weights[r], "affected": r in affected})
fair = pd.DataFrame(rows)
fair.to_csv(OUT_DATA / "fairness.csv", index=False)
src_fair = f"build/data/report/fairness.csv ({SCRIPT}, draws of {inp.choice_model})"


def weighted_quantile(values, w, q) -> float:
    order = np.argsort(values)
    v, cw = np.asarray(values)[order], np.cumsum(np.asarray(w)[order])
    return float(v[np.searchsorted(cw, q * cw[-1])])


q = R["population_quantile"]
summary = []
for s, g in fair.groupby("scenario_id"):
    worst = g[g["rank"] == g["rank"].max()]
    low = g.loc[g["p_vs_best"].idxmin()]
    summary.append({"scenario_id": s, "national_rank": int(rk.loc[s, "rank_national"]), "worst_rank": int(g["rank"].max()),
                    "worst_rank_regions": ", ".join(R["region_names"][x] for x in worst["region"]),
                    "min_p": float(low["p_vs_best"]), "min_p_region": R["region_names"][low["region"]],
                    "min_p_against": name(low["best_other"]),
                    "q_p": weighted_quantile(g["p_vs_best"], g["weight"], q),
                    "q_rank": -weighted_quantile(-g["rank"].to_numpy(float), g["weight"], q),
                    "best_rank": int(g["rank"].min())})
summary = pd.DataFrame(summary).sort_values("national_rank")
summary.to_csv(OUT_DATA / "fairness_summary.csv", index=False)
src_fs = f"build/data/report/fairness_summary.csv ({SCRIPT})"
N.add("fair.q", q, "level", S7, "population quantile of the weighted check", "config report.population_quantile")
for _, r in summary.iterrows():
    k = f"fair.{slug(r['scenario_id'])}"
    N.add(f"{k}.worst_rank", r["worst_rank"], "rank", S7, f"worst regional rank of {name(r['scenario_id'])}", src_fs)
    N.add(f"{k}.worst_rank_regions", r["worst_rank_regions"], "text", S7, "regions with this rank", src_fs)
    N.add(f"{k}.min_p", r["min_p"], "probability", S7,
          f"lowest regional share choosing {name(r['scenario_id'])} over the best other scenario of the region", src_fs)
    N.add(f"{k}.min_p_region", r["min_p_region"], "text", S7, "region of that share", src_fs)
    N.add(f"{k}.min_p_against", r["min_p_against"], "text", S7, "best other scenario there", src_fs)
    N.add(f"{k}.q_p", r["q_p"], "probability", S7, f"population-weighted quantile of that share", src_fs)
    N.add(f"{k}.q_rank", r["q_rank"], "rank", S7, "population-weighted quantile of the rank (worst side)", src_fs)
by_p = summary.sort_values(["min_p", "worst_rank"], ascending=[False, True])
by_rank = summary.sort_values(["worst_rank", "min_p"], ascending=[True, False])
by_q = summary.sort_values(["q_p", "q_rank"], ascending=[False, True])
for tag, table_ in (("maximin", by_p), ("maximin_rank", by_rank), ("weighted", by_q)):
    first_, second_ = table_.iloc[0], table_.iloc[1]
    N.add(f"fair.{tag}.name", name(first_["scenario_id"]), "text", S7, f"best scenario by {tag}", src_fs)
    N.add(f"fair.{tag}.second", name(second_["scenario_id"]), "text", S7, f"second scenario by {tag}", src_fs)
    for which, row_ in (("first", first_), ("second", second_)):
        N.add(f"fair.{tag}.{which}.min_p", row_["min_p"], "probability", S7, f"lowest share, {which} by {tag}", src_fs)
        N.add(f"fair.{tag}.{which}.min_p_region", row_["min_p_region"], "text", S7, "its region", src_fs)
        N.add(f"fair.{tag}.{which}.min_p_against", row_["min_p_against"], "text", S7, "against", src_fs)
        N.add(f"fair.{tag}.{which}.worst_rank", row_["worst_rank"], "rank", S7, f"worst rank, {which} by {tag}", src_fs)
        N.add(f"fair.{tag}.{which}.q_p", row_["q_p"], "probability", S7, f"weighted quantile, {which} by {tag}", src_fs)
N.add("fair.maximin.same_as_national", "yes" if by_p.iloc[0]["scenario_id"] == REF else "no", "text", S7,
      f"maximin winner = national rank 1 ({name(REF)})", src_fs)
N.add("fair.weighted.same_as_maximin", "yes" if by_q.iloc[0]["scenario_id"] == by_p.iloc[0]["scenario_id"] else "no",
      "text", S7, "population-weighted winner = maximin winner", src_fs)
N.add("fair.n_changes_weighted", int((by_q["scenario_id"].to_numpy() != by_p["scenario_id"].to_numpy()).sum()),
      "count", S7, "scenarios whose position differs between the maximin and the weighted order", src_fs)

# ---------------------------------------------------------------------------------------------------------------------
# 4.5 Weather years
# ---------------------------------------------------------------------------------------------------------------------
wy = pd.read_csv(inp.weather_rankings)
src_wy = f"{inp.weather_rankings} (rule weather_year_summary)"
ws = R["weather_scenario"]
weather_pairs = []
for year in p.weather_years:
    for group, tag in GROUP_TAGS.items():
        t = wy[(wy["weather_year"] == year) & (wy["scenario_set"] == "all") & (wy["group"] == tag)].set_index("scenario_id")
        top = t["rank"].idxmin()
        N.add(f"wy{year}.{tag.lower()}.rank1", name(top), "text", S5, f"rank 1 in {year}, {group}", src_wy)
        N.add(f"wy{year}.{tag.lower()}.p1", t.loc[top, "p_rank1"], "probability", S5, f"P(rank 1) in {year}, {group}", src_wy)
    u, samples, region_samples = draws[year]
    nat = samples["national"]
    pc = pairwise_choice(region_samples, weights, REF, ws, CI, CI_TYPE)
    du = u.loc[REF, "utility_national"] - u.loc[ws, "utility_national"]
    weather_pairs.append({"weather_year": year, "utility_diff": du, "p_order": float((nat[REF] > nat[ws]).mean()), **pc})
    k = f"wy{year}.{slug(REF)}.{slug(ws)}"
    N.add(f"{k}.du", du, "utility", S5, f"U({name(REF)}) - U({name(ws)}), {year}", src_pairs)
    N.add(f"{k}.p", pc["p_mean"], "probability", S5, f"share choosing {name(REF)} over {name(ws)}, {year}", src_pairs)
    N.add(f"{k}.low", pc["p_low"], "probability", S5, f"lower end of the HDI, {year}", src_pairs)
    N.add(f"{k}.high", pc["p_high"], "probability", S5, f"upper end of the HDI, {year}", src_pairs)
    N.add(f"wy{year}.ties", spans_text(year), "text", S5, f"tie groups (ranks) {year}, Switzerland",
          "build/data/report/tie_groups.csv")
    N.add(f"wy{year}.n", len(u), "count", S5, f"scenarios in {year}", src_wy)
    sy = pd.read_csv(inp.scenario_summary[p.weather_years.index(year)]).set_index("scenario_id")
    common = sorted(set(wy.loc[wy["scenario_set"] == "common", "scenario_id"]))
    N.add(f"wy{year}.price_min", sy.loc[common, "price_change"].min(), "share", S5,
          f"lowest price change of the common scenarios, {year}", inp.scenario_summary[p.weather_years.index(year)])
    N.add(f"wy{year}.price_max", sy.loc[common, "price_change"].max(), "share", S5,
          f"highest price change of the common scenarios, {year}", inp.scenario_summary[p.weather_years.index(year)])
    for s in common:
        N.add(f"wy{year}.{slug(s)}.import", sy.loc[s, "import_share"], "share", S5, f"import share of {name(s)}, {year}",
              inp.scenario_summary[p.weather_years.index(year)])
pd.DataFrame(weather_pairs).to_csv(OUT_DATA / "weather_pairs.csv", index=False)
N.add("wy.other_years", " and ".join(str(y) for y in p.weather_years if y != YEAR), "text", S5,
      "weather years of the sensitivity", "config sensitivity.weather_years")
N.add("wy.all_years", ", ".join(str(y) for y in p.weather_years[:-1]) + f" and {p.weather_years[-1]}", "text", S5,
      "all weather years", "config sensitivity.weather_years")
wp = pd.DataFrame(weather_pairs).set_index("weather_year")
N.add("wy.n_hdi_half", int(((wp["p_low"] <= 0.5) & (wp["p_high"] >= 0.5)).sum()), "count", S5,
      f"weather years in which the HDI of {name(REF)} over {name(ws)} contains 50 %", src_pairs)
N.add("wy.hdi_half_years", " and ".join(str(y) for y in wp.index[(wp["p_low"] <= 0.5) & (wp["p_high"] >= 0.5)]),
      "text", S5, "these years", src_pairs)
# Share choosing the reference over the weather scenario: an even split (no percentage) where the HDI contains 50 %
for year in p.weather_years:
    w = wp.loc[year]
    if w["p_low"] <= 0.5 <= w["p_high"]:
        text = (f"citizens are evenly split between {name(REF)} and {name(ws)}, and the {100 * CI:g} % HDI of the share "
                f"contains 50 %")
    else:
        text = (f"{100 * w['p_mean']:.1f} % of citizens would choose {name(REF)} over {name(ws)}, and the "
                f"{100 * CI:g} % HDI lies {'above' if w['p_low'] > 0.5 else 'below'} 50 %")
    N.add(f"wy{year}.split", text, "text", S5, f"choice between {name(REF)} and {name(ws)}, {year}", src_pairs)
du_main = wp.loc[YEAR, "utility_diff"]
for year in p.weather_years:
    if year != YEAR:
        N.add(f"wy{year}.du_ratio", du_main / wp.loc[year, "utility_diff"], "ratio", S5,
              f"utility difference {name(REF)} - {name(ws)} in {YEAR} / in {year}", src_pairs)
common_rank = wy[(wy["scenario_set"] == "common") & (wy["group"] == "national")]
rank_table = common_rank.pivot(index="scenario_id", columns="weather_year", values="rank")
rank_table.to_csv(OUT_DATA / "weather_ranks.csv")
for s, r in rank_table.iterrows():
    for year in p.weather_years:
        N.add(f"wyc{year}.{slug(s)}.rank", r[year], "rank", S5,
              f"rank of {name(s)} among the common scenarios, {year}", src_wy)
moves = rank_table.max(axis=1) - rank_table.min(axis=1)
N.add("wyc.max_move", moves.max(), "count", S5, "largest rank change of a common scenario between weather years", src_wy)
N.add("wyc.n_common", len(rank_table), "count", S5, "scenarios in all weather years", src_wy)
N.add("wyc.n_constant", int((moves == 0).sum()), "count", S5, "common scenarios with the same rank in all years", src_wy)
N.add("wyc.constant", join_and(name(s) for s in rank_table.index[moves == 0]), "text", S5,
      "these scenarios", src_wy)

# ---------------------------------------------------------------------------------------------------------------------
# 4.6 Sensitivities
# ---------------------------------------------------------------------------------------------------------------------
labels = R["variant_labels"]
listed = R["sensitivities"]                     # the sensitivities of the thesis, in the order of the Methods chapter
phrases = R["variant_phrases"]
missing = [x["id"] for x in listed if x["id"] not in labels or x["id"] not in phrases]
if missing:
    raise KeyError(f"sensitivities without a label or phrase in report.variant_labels / variant_phrases: {missing}")

# reference price: common shift of the regional reference prices in the regional main analysis (rule
# regional_reference_price), Switzerland and each language group
p_ref = p.reference_price
N.add("price_year", p.reference_year, "year", S6, "price year of the reference price and EUR/CHF rate",
      "config price.reference_year")
N.add("pref.ref", p_ref, "price", S6, "today's reference price p_ref", "config price.energy_reference_ct_per_kwh")
curve = pd.read_csv(inp.reference_price_curve_regional)
src_curve = f"{inp.reference_price_curve_regional} (rule regional_reference_price)"
shift_lo, shift_hi = curve["shift_rp_kwh"].min(), curve["shift_rp_kwh"].max()
N.add("pref.reg.low", p_ref + shift_lo, "price", S6, "lowest p_ref of the regional sweep", src_curve)
N.add("pref.reg.high", p_ref + shift_hi, "price", S6, "highest p_ref of the regional sweep", src_curve)
N.add("pref.reg.step", float(np.diff(np.sort(curve["shift_rp_kwh"].unique())).min()), "price", S6,
      "step of the regional sweep", src_curve)
rsw = pd.read_csv(inp.reference_price_switches_regional)
src_rsw = f"{inp.reference_price_switches_regional} (rule regional_reference_price)"
sweep_leaders = {}
for tag in GROUP_TAGS.values():
    c = curve[(curve["region"] == tag) & (curve["rank"] == 1)].sort_values("shift_rp_kwh")
    sweep_leaders[tag] = set(c["scenario_id"])
    k = f"pref.reg.{tag.lower()}"
    N.add(f"{k}.n_leaders", c["scenario_id"].nunique(), "count", S6, f"scenarios on rank 1 over the sweep, {tag}",
          src_curve)
    N.add(f"{k}.rank1_low", name(c.iloc[0]["scenario_id"]), "text", S6, f"rank 1 at the lowest p_ref, {tag}", src_curve)
    N.add(f"{k}.p1_low", c.iloc[0]["p_rank1"], "probability", S6, f"its P(rank 1) at the lowest p_ref, {tag}", src_curve)
    N.add(f"{k}.rank1_high", name(c.iloc[-1]["scenario_id"]), "text", S6, f"rank 1 at the highest p_ref, {tag}",
          src_curve)
    N.add(f"{k}.p1_high", c.iloc[-1]["p_rank1"], "probability", S6, f"its P(rank 1) at the highest p_ref, {tag}",
          src_curve)
    x = rsw[rsw["region"] == tag]
    N.add(f"{k}.n_switches", len(x), "count", S6, f"changes of rank 1 over the sweep, {tag}", src_rsw)
    if len(x):
        x = x.iloc[0]
        N.add(f"{k}.switch", p_ref + x["switch_shift_rp_kwh"], "price", S6,
              f"p_ref below which {name(x['rank1_below'])} ranks first, {tag}", src_rsw)
        N.add(f"{k}.switch_below", -x["switch_shift_rp_kwh"] / p_ref, "share", S6, "that p_ref below today's value",
              src_rsw)
        N.add(f"{k}.switch_scenario", name(x["rank1_below"]), "text", S6, f"rank 1 below the switch, {tag}", src_rsw)

# cost factors of the regional analysis (rule cost_scale_regional): costs in 2025 prices and exchange rates of the
# base years, both as factors on C_s
cs = pd.read_csv(inp.cost_scale_curve)
src_cs = f"{inp.cost_scale_curve} (rule cost_scale_regional)"
cs_rank1 = {}
for label in [e for e in p.cost_scale_factors if isinstance(e, str)]:
    k = f"cs.{label}"
    for tag in GROUP_TAGS.values():
        c = cs[(cs["cost_scale_label"] == label) & (cs["region"] == tag)].sort_values("rank").iloc[0]
        cs_rank1[(label, tag)] = c["scenario_id"]
        if tag == "national":
            N.add(f"{k}.factor", c["cost_scale_factor"], "factor", S6, f"cost factor {label}", src_cs)
            N.add(f"{k}.rank1", name(c["scenario_id"]), "text", S6, f"national rank 1 with cost factor {label}", src_cs)
            N.add(f"{k}.p1", c["p_rank1"], "probability", S6, f"P(rank 1) with cost factor {label}", src_cs)
er = [x["id"] for x in listed if x["kind"] == "cost_scale" and p.cost_scale_conversions[x["id"]]["method"]
      == "exchange_rate"]
er_p1 = [cs[(cs["cost_scale_label"] == x) & (cs["region"] == "national") & (cs["rank"] == 1)]["p_rank1"].iloc[0]
         for x in er]
N.add("er.min_p1", min(er_p1), "probability", S6, "lowest national P(rank 1) with the exchange rates of the base years",
      src_cs)
N.add("er.years", join_and(str(p.cost_scale_conversions[x]["year"]) for x in er), "text", S6,
      "years of the exchange-rate variants", "config sensitivity.cost_scale_conversions")
N.add("er.n_rank1", len({cs_rank1[(x, "national")] for x in er}), "count", S6,
      "scenarios on national rank 1 with these exchange rates", src_cs)

# runs (scripts/sensitivity_runs.sh, all weather years) and in-run variants (sensitivity_regional.csv of each main run)
sens_all = pd.read_csv(inp.sensitivity_summary)
src_sens = f"{inp.sensitivity_summary} (scripts/sensitivity_summary.py over docs/sensitivities)"
main_rank1 = sens_all[sens_all["variant"] == "main"].set_index("weather_year")["rank1_national"]
run_ids = [x["id"] for x in listed if x["kind"] in ("run", "in_run")]
sens = sens_all[sens_all["variant"].isin(run_ids)].copy().reset_index(drop=True)
absent = [(v, y) for v in run_ids for y in p.weather_years
          if not ((sens["variant"] == v) & (sens["weather_year"] == y)).any()]
if absent:
    raise ValueError(f"sensitivities without results in {inp.sensitivity_summary}: {absent}")
sens["changes_rank1"] = sens["rank1_national"] != sens["weather_year"].map(main_rank1)
sens["label"] = sens["variant"].map(labels)
changed = sens[sens["changes_rank1"]]

# one row per sensitivity of the list: does the national rank 1 change in at least one weather year, does rank 1 of a
# language group differ from the national one
rows = []
for x in listed:
    v, kind = x["id"], x["kind"]
    if kind in ("run", "in_run"):
        g = sens[sens["variant"] == v]
        years, change = list(g["weather_year"]), bool(g["changes_rank1"].any())
        lang = bool(g["regional_rank1_differs"].any())
        change_years = list(g.loc[g["changes_rank1"], "weather_year"])
    elif kind == "cost_scale":
        years = [YEAR]
        change = cs_rank1[(v, "national")] != main_rank1[YEAR]
        lang = any(cs_rank1[(v, t)] != cs_rank1[(v, "national")] for t in GROUP_TAGS.values())
        change_years = [YEAR] if change else []
    elif kind == "sweep":
        years = [YEAR]
        change = len(sweep_leaders["national"]) > 1
        lang = any(sweep_leaders[t] != sweep_leaders["national"] for t in GROUP_TAGS.values())
        change_years = [YEAR] if change else []
    else:
        raise ValueError(f"unknown kind {kind!r} of sensitivity {v}")
    rows.append({"id": v, "label": labels[v], "kind": kind, "years": ", ".join(map(str, years)),
                 "changes_rank1": change, "change_years": ", ".join(map(str, change_years)),
                 "language_group_differs": lang})
slist = pd.DataFrame(rows)
slist.to_csv(OUT_DATA / "sensitivity_list.csv", index=False)
src_list = f"build/data/report/sensitivity_list.csv ({SCRIPT}, config report.sensitivities)"
N.add("sens.list.n", len(slist), "count", S6, "sensitivities of the thesis (report.sensitivities)", src_list)
N.add("sens.list.n_changed", int(slist["changes_rank1"].sum()), "count", S6,
      "sensitivities that change the national rank 1 in at least one weather year", src_list)
N.add("sens.list.changed", join_and(phrases[v] for v in slist.loc[slist["changes_rank1"], "id"]), "text", S6,
      "these sensitivities", src_list)
N.add("sens.list.n_all_years", int(slist["kind"].isin(["run", "in_run"]).sum()), "count", S6,
      "sensitivities computed for all weather years", src_list)
N.add("sens.list.n_main_year", int((~slist["kind"].isin(["run", "in_run"])).sum()), "count", S6,
      f"sensitivities computed for {YEAR} only", src_list)
N.add("sens.list.n_lang", int(slist["language_group_differs"].sum()), "count", S6,
      "sensitivities in which rank 1 of a language group differs from the national rank 1 in a weather year",
      src_list)
for year in p.weather_years:
    N.add(f"sens{year}.n_changed", int((changed["weather_year"] == year).sum()), "count", S6,
          f"sensitivities with another national rank 1, {year}", src_sens)
    ok = sens[(sens["weather_year"] == year) & ~sens["changes_rank1"]]
    N.add(f"sens{year}.min_p1_kept", ok["p_rank1_national"].min(), "probability", S6,
          f"lowest P(rank 1) of {name(REF)} among the sensitivities that keep it on rank 1, {year}", src_sens)
    N.add(f"sens{year}.min_p1_kept_variant", phrases[ok.loc[ok["p_rank1_national"].idxmin(), "variant"]], "text", S6,
          f"that sensitivity, {year}", src_sens)
kept = sens[~sens["changes_rank1"]]
kept_min = {y: phrases[kept.loc[kept.loc[kept["weather_year"] == y, "p_rank1_national"].idxmin(), "variant"]]
            for y in p.weather_years if y != YEAR}
N.add("sens.min_kept_variants", (f"{next(iter(kept_min.values()))} in both years" if len(set(kept_min.values())) == 1
                                 else join_and(f"{v} in {y}" for y, v in kept_min.items())), "text", S6,
      f"sensitivities with the lowest P(rank 1) of the kept rank 1, weather years other than {YEAR}", src_sens)
for tag, variants in (("ticino", R["ticino_variants"]),):
    v = sens[sens["variant"].isin(variants)]
    N.add(f"sens.{tag}.n_changed", int(v["changes_rank1"].sum()), "count", S6,
          f"{tag} variants with another national rank 1, all years", src_sens)
    N.add(f"sens.{tag}.min_p1", v["p_rank1_national"].min(), "probability", S6,
          f"lowest P(rank 1) of the national rank 1 in the {tag} variants, all years", src_sens)
for _, r in sens.iterrows():
    k = f"sens{r['weather_year']}.{re.sub(r'[^a-z0-9]+', '_', r['variant'].lower()).strip('_')}"
    N.add(f"{k}.rank1", name(r["rank1_national"]), "text", S6, f"rank 1, {r['label']}, {r['weather_year']}", src_sens)
    N.add(f"{k}.p1", r["p_rank1_national"], "probability", S6, f"P(rank 1), {r['label']}, {r['weather_year']}", src_sens)
    N.add(f"{k}.gap", r["utility_gap_1_2_national"], "utility", S6,
          f"utility rank 1 - rank 2, {r['label']}, {r['weather_year']}", src_sens)
    for tag in ("DE_CH", "FR_CH"):
        N.add(f"{k}.{tag.lower()}.rank1", name(r[f"rank1_{tag}"]), "text", S6,
              f"rank 1 in {tag.replace('_', '-')}, {r['label']}, {r['weather_year']}", src_sens)
        N.add(f"{k}.{tag.lower()}.p1", r[f"p_rank1_{tag}"], "probability", S6,
              f"P(rank 1) in {tag.replace('_', '-')}, {r['label']}, {r['weather_year']}", src_sens)
N.add("sens.n_lang_differs", int(sens["regional_rank1_differs"].sum()), "count", S6,
      "sensitivity runs (variant x weather year) in which rank 1 of DE-CH or FR-CH differs from the national rank 1",
      src_sens)
sens.to_csv(OUT_DATA / "sensitivity.csv", index=False)

# wind ownership: the same regional analysis with the attributes of the run report.wind_variant (wind owned by the
# public), draw by draw; changes of the national ranks and of all pairwise choice probabilities against the main run
wv, wsc = R["wind_variant"], R["wind_scenario"]
src_wind = f"build/data/report/wind_ownership.csv ({SCRIPT}: docs/sensitivities/<year>/{wv}/regional_attributes.csv, " \
           f"draws of {inp.choice_model})"
wind_rows, rank_rows = [], []
for year, path in zip(p.weather_years, inp.wind_attributes):
    uv, _, _, rsv = regional_utilities(pd.read_csv(path), weights, coefficients_of_region, **model)
    uv = uv.set_index("scenario_id")
    um, sm, rsm = draws[year]
    rank_main = um["utility_national"].rank(ascending=False, method="first")
    rank_var = uv["utility_national"].rank(ascending=False, method="first")
    for s in rank_main.index:
        rank_rows.append({"weather_year": year, "scenario_id": s, "rank_main": int(rank_main[s]),
                          "rank_variant": int(rank_var[s])})
    ids = list(rank_main.index)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            pm = pairwise_choice(rsm, weights, a, b, CI, CI_TYPE)["p_mean"]
            pv = pairwise_choice(rsv, weights, a, b, CI, CI_TYPE)["p_mean"]
            wind_rows.append({"weather_year": year, "scenario_1": a, "scenario_2": b, "p_main": pm, "p_variant": pv,
                              "diff": pv - pm})
wind = pd.DataFrame(wind_rows)
wind.to_csv(OUT_DATA / "wind_ownership.csv", index=False)
wranks = pd.DataFrame(rank_rows)
wranks.to_csv(OUT_DATA / "wind_ownership_ranks.csv", index=False)
wranks["shift"] = (wranks["rank_variant"] - wranks["rank_main"]).abs()
N.add("wind.label", phrases[wv], "text", S6, "label of the wind-ownership sensitivity",
      "config report.variant_labels")
N.add("wind.max_rank_shift", wranks["shift"].max(), "count", S6, "largest national rank change, all years", src_wind)
N.add("wind.n_shifted", int((wranks["shift"] > 0).sum()), "count", S6,
      "scenario-years with another national rank", src_wind)
N.add("wind.max_dp", wind["diff"].abs().max(), "pp", S6,
      "largest change of a pairwise choice probability, all pairs and years (share, not percent)", src_wind)
big = wind.loc[wind["diff"].abs().idxmax()]
N.add("wind.max_dp_pair", f"{name(big['scenario_1'])} and {name(big['scenario_2'])}", "text", S6,
      "pair with the largest change", src_wind)
N.add("wind.max_dp_year", big["weather_year"], "year", S6, "its weather year", src_wind)
N.add("wind.max_dp_pct", 100 * wind["diff"].abs().max(), "pp", S6,
      "largest change of a pairwise choice probability in percentage points", src_wind)
for year in p.weather_years:
    r = wranks[(wranks["weather_year"] == year) & (wranks["scenario_id"] == wsc)].iloc[0]
    N.add(f"wind{year}.rank_main", r["rank_main"], "rank", S6, f"national rank of {name(wsc)}, main, {year}", src_wind)
    N.add(f"wind{year}.rank_variant", r["rank_variant"], "rank", S6, f"national rank of {name(wsc)}, variant, {year}",
          src_wind)
    w = wind[(wind["weather_year"] == year) & ((wind["scenario_1"] == REF) & (wind["scenario_2"] == wsc)
                                               | (wind["scenario_1"] == wsc) & (wind["scenario_2"] == REF))].iloc[0]
    sign = 1 if w["scenario_1"] == wsc else -1           # share choosing wind over the reference
    pm, pv = (w["p_main"], w["p_variant"]) if sign == 1 else (1 - w["p_main"], 1 - w["p_variant"])
    N.add(f"wind{year}.p_main", pm, "probability", S6, f"share choosing {name(wsc)} over {name(REF)}, main, {year}",
          src_wind)
    N.add(f"wind{year}.p_variant", pv, "probability", S6, f"the same with {labels[wv]}, {year}", src_wind)
    ww = wind[(wind["weather_year"] == year) & ((wind["scenario_1"] == wsc) | (wind["scenario_2"] == wsc))]
    N.add(f"wind{year}.max_dp_pct", 100 * ww["diff"].abs().max(), "pp", S6,
          f"largest change of a pairwise probability of {name(wsc)} in percentage points, {year}", src_wind)
    N.add(f"wind{year}.max_shift", wranks.loc[wranks["weather_year"] == year, "shift"].max(), "count", S6,
          f"largest national rank change, {year}", src_wind)
# ---------------------------------------------------------------------------------------------------------------------
# Outputs: number list (csv, md) and tables
# ---------------------------------------------------------------------------------------------------------------------
table = N.table()
table.to_csv(snakemake.output.numbers_csv, index=False)

md = [f"# Numbers of the results chapter ({p.choice_model}, weather years "
      f"{', '.join(map(str, p.weather_years))})", "",
      f"Written by `{SCRIPT}` (rule report_numbers). Do not edit: change the pipeline and re-run. Every number of "
      f"`{p.text_output}` is a placeholder `<<key>>` of `{p.template}` and comes from this list.", "",
      "Rounding: probabilities 2 decimals here, in the text as percent with 1 decimal; shares and percentages 1 "
      "decimal (%); utilities 3 decimals; coefficients 2 decimals; prices 2 decimals (Rp./kWh). Column *text* is the "
      "LaTeX form.", "",
      f"Credible intervals: {100 * CI:g} % {CI_TYPE.upper()} over {n_draws:,} posterior draws.", ""]
for section, t in table.groupby("section", sort=False):
    md += [f"## {section}", "", "| key | description | value | unit | text | source |", "|---|---|---|---|---|---|"]
    for _, r in t.iterrows():
        cells = [f"`{r['key']}`", r["description"], r["rounded"], r["unit"], f"`{r['tex']}`", r["source"]]
        md.append("| " + " | ".join(str(c).replace("|", "\\|") for c in cells) + " |")
    md.append("")
Path(snakemake.output.numbers_md).write_text("\n".join(md))


def write_table(path, header: list, align: str, rows: list) -> None:
    """booktabs tabular; header: list of header rows (two-line headers)."""
    lines = [f"\\begin{{tabular}}{{{align}}}", "\\toprule", *(" & ".join(h) + " \\\\" for h in header), "\\midrule"]
    lines += [" & ".join(r) + " \\\\" for r in rows]
    lines += ["\\bottomrule", "\\end{tabular}", ""]
    Path(path).write_text("\n".join(lines))


def num(key) -> str:
    """Table cell of a registered number (as in the text, percent without the % sign)."""
    r = table.set_index("key").loc[key]
    return r["tex"].replace("\\,\\%", "")


pct = "[\\%]"
write_table(snakemake.output.table_national, [
    ["Rank", "Scenario", "Mean", CI_LABEL, "P(rank 1)", "Tie"],
    ["", "", "utility", "", pct, "group"]], "rlrcrc",
    [[num(f"nat.{slug(s)}.rank"), tex_text(name(s)), num(f"nat.{slug(s)}.u"),
      f"{num(f'nat.{slug(s)}.u_low')} to {num(f'nat.{slug(s)}.u_high')}", num(f"nat.{slug(s)}.p1"),
      num(f"nat.{slug(s)}.tie")] for s in national.index])
regions_sorted = first.sort_values("weight", ascending=False)
write_table(snakemake.output.table_regions, [
    ["Region", "Coeffi-", "Pop.", "Rank 1", "P(rank 1)", f"{name(R['map_pair'][0])}"],
    ["", "cients", pct, "", pct, f"over {name(R['map_pair'][1])}"],
    ["", "", "", "", "", pct]], "llrlrr",
    [[r["name"], coefficients_of_region[r["region"]], num(f"reg.{r['region'].lower()}.pop"),
      tex_text(name(r["scenario_id"])), num(f"reg.{r['region'].lower()}.p1"), num(f"reg.{r['region'].lower()}.p_map")]
     for _, r in regions_sorted.iterrows()])
rows = []
for _, r in changed.sort_values(["weather_year", "label"]).iterrows():
    k = f"sens{r['weather_year']}.{re.sub(r'[^a-z0-9]+', '_', r['variant'].lower()).strip('_')}"
    rows.append([str(r["weather_year"]), tex_text(r["label"]), num(f"{k}.rank1"), num(f"{k}.p1"), num(f"{k}.gap")])
write_table(snakemake.output.table_sensitivity, [
    ["Year", "Variant", "Rank 1", "P(rank 1)", "Gap to"],
    ["", "", "", pct, "rank 2"]], "lllrr", rows)
write_table(snakemake.output.table_fairness, [
    ["Scenario", "Rank", "Worst", "Region of", "Lowest", "Region of", "Weighted"],
    ["", "CH", "rank", "worst rank", f"share {pct}", "lowest share", pct]], "lrrlrlr",
    [[tex_text(name(s)), num(f"nat.{slug(s)}.rank"), num(f"fair.{slug(s)}.worst_rank"),
      tex_text(r["worst_rank_regions"]) if "," not in r["worst_rank_regions"]
      else f"{len(r['worst_rank_regions'].split(', '))} regions",
      num(f"fair.{slug(s)}.min_p"), tex_text(r["min_p_region"]), num(f"fair.{slug(s)}.q_p")]
     for s, r in summary.set_index("scenario_id").iterrows()])
# ---------------------------------------------------------------------------------------------------------------------
# Appendix: per weather year (a) attributes and national ranking, (b) imports by carrier; all scenarios of the year in
# the order of report.appendix_order (Table tab:scenarios). Caption below the table.
# ---------------------------------------------------------------------------------------------------------------------
def cell(value, decimals: int, signed: bool = False) -> str:
    """Number for the appendix tables: thousands separator ', sign for signed values, negative numbers in math mode."""
    if value is None or pd.isna(value):
        return "--"
    text = f"{value:+,.{decimals}f}" if signed else f"{value:,.{decimals}f}"
    text = text.replace(",", "'")
    if re.fullmatch(r"[+-]0\.?0*", text):
        text = text[1:]                                        # no sign on zero
    return f"${text}$" if text.startswith(("-", "+")) else text


def table_env(lines: list, caption: str, label: str) -> str:
    return "\n".join(["\\begin{table}[htbp]", "  \\centering", "  \\footnotesize",
                      f"  \\setlength{{\\tabcolsep}}{{{R['appendix_tabcolsep_pt']}pt}}", *("  " + l for l in lines),
                      f"  \\caption{{{caption}}}", f"  \\label{{{label}}}", "\\end{table}", ""])


scenario_years = pd.read_csv(inp.scenario_years)
appendix = []
for year, summary_path in zip(p.weather_years, inp.scenario_summary):
    sy = pd.read_csv(summary_path).set_index("scenario_id")
    dy = scenario_years[scenario_years["weather_year"] == year].set_index("scenario_id")
    ry = wy[(wy["weather_year"] == year) & (wy["scenario_set"] == "all") & (wy["group"] == "national")].set_index(
        "scenario_id")
    order = [s for s in R["appendix_order"] if s in sy.index]
    cost = dy["system_cost_meur"] / dy.loc[base, "system_cost_meur"] - 1
    pct = lambda v: 100 * v                                    # noqa: E731
    rows_a, rows_b = [], []
    for s in order:
        rows_a.append([tex_text(name(s)), cell(dy.loc[s, "final_energy_twh"], 2), cell(pct(cost[s]), 1, True),
                       cell(pct(sy.loc[s, "price_change"]), 1, True), cell(pct(sy.loc[s, "relative_land"]), 2),
                       cell(pct(sy.loc[s, "source_wind"]), 1), cell(pct(sy.loc[s, "source_gas"]), 1),
                       cell(pct(sy.loc[s, "source_biomass"]), 1), cell(pct(sy.loc[s, "ownership_commercial"]), 1),
                       cell(pct(sy.loc[s, "ownership_community"]), 1), cell(ry.loc[s, "utility"], 3),
                       str(int(ry.loc[s, "rank"]))])
        share = cell(pct(dy.loc[s, "share_clipped"]), 1)
        if abs(dy.loc[s, "share_clipped"] - dy.loc[s, "share_unclipped"]) > 1e-12:
            share += f" ({cell(pct(dy.loc[s, 'share_unclipped']), 1)})"
        rows_b.append([tex_text(name(s)), *(cell(dy.loc[s, c], 2) for c in ("net_electricity_twh", "natgas_twh",
                       "hydrogen_twh", "synmethane_twh", "syndiesel_twh", "sum_twh", "final_energy_twh")), share])
    head_a = ["Scenario & Final & Cost & Price & Land & Wind & Gas & Bio- & Owner & Owner & Utility & Rank \\\\",
              " & energy & change & change & & & & mass & comm. & commun. & & \\\\",
              " & [TWh] & [\\%] & [\\%] & [\\%] & [\\%] & [\\%] & [\\%] & [\\%] & [\\%] & [--] & [--] \\\\"]
    head_b = ["Scenario & Electricity & Natural & Hydrogen & Synthetic & Synthetic & Total & Final & Import \\\\",
              " & (net) & gas & & methane & diesel & & energy & share \\\\",
              " & [TWh] & [TWh] & [TWh] & [TWh] & [TWh] & [TWh] & [TWh] & [\\%] \\\\"]
    for head, rows, align in ((head_a, rows_a, "lrrrrrrrrrrr"), (head_b, rows_b, "lrrrrrrrr")):
        lines = [f"\\begin{{tabular}}{{@{{}}{align}@{{}}}}", "\\toprule", *head, "\\midrule",
                 *(" & ".join(r) + " \\\\" for r in rows), "\\bottomrule", "\\end{tabular}"]
        if head is head_a:
            appendix.append(table_env(lines, (
                f"Scenario attributes and national ranking, weather year {year}. Cost change: total system cost of "
                f"the Swiss locations relative to {name(base)} in the same weather year, computed from the result files. "
                f"Price change: relative to today's energy price, as in the main analysis. Shares of land, sources "
                f"and ownership are national, aggregated over all regions. Utility: posterior mean for Switzerland. "
                f"Rank among the {len(order)} scenarios of {year}."), f"tab:app_scenarios_{year}"))
        else:
            appendix.append(table_env(lines, (
                f"Annual net imports by carrier, weather year {year}. Import share: total imports over final energy, "
                f"limited to the range 0 to 100\\,\\% in the choice model. Values before this limit are given in "
                f"brackets where they differ. Negative values are net exports."), f"tab:app_scenarios_{year}_imports"))
Path(snakemake.output.table_appendix).write_text(
    "% Appendix tables, generated by scripts/report_numbers.py (rule report_numbers). Needs booktabs.\n\n"
    + "\n".join(appendix))
print(f"{len(table)} numbers, {len(changed)} sensitivities with another rank 1")
