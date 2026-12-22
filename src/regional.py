"""
Regional analysis on the 23 Swiss locations of the Calliope model (20 cantons, the merged regions AI_AR,
BL_BS, NW_OW, and TI).

- Attributes per region r and scenario: land use, technology and ownership shares from the region's own
  capacities; price change with the national system cost per kWh and the reference values of the region (cost_scope
  energy: the same p_ref, surcharge and VAT in every region; otherwise the region's ElCom values); import share
  national (same value in every region); transmission attributes.transmission_change.
- Utility per region with the coefficients of the region's coefficient group (regions.language, mapped to the model
  file by data.choice_models.<entry>.coefficients; the measured model has one Swiss set), draw by draw: posterior
  draw i is used for all regions of a group.
- Aggregation: population-weighted mean of the utility samples (and point utilities) over the included
  regions, per language region and nationally; rank, credible interval and P(rank 1) as in the national
  analysis (utility.rankings_from_utilities).
"""
import pandas as pd

from config import (ATTRIBUTE_COLUMN_TO_MODEL_TERM, CANTON_LANGUAGE, ELECTRICITY_CARRIER, FOREIGN_CODES, LANGUAGE_GROUPS,
                    TRANSMISSION_CHANGE, TRANSMISSION_TECH, region_of_canton)
from load_data import (
    compute_land_from_capacity, compute_ownership_shares, compute_technology_mix_shares,
    elcom_reference_from_prices, load_scenario_capacity, price_change_from_cost, price_reference_columns,
)
from utility import compute_utility, compute_utility_samples, probability_rank1, rank_scenarios, rankings_from_utilities

def municipality_regions(cantons: pd.DataFrame, overrides: dict) -> pd.Series:
    """bfs_nr -> Calliope region, from fetch_municipality_cantons plus overrides {bfs_nr: canton} for
    municipalities without a canton in the register."""
    canton = dict(zip(cantons["bfs_nr"], cantons["canton"]))
    canton.update({int(k): v for k, v in overrides.items()})
    return pd.Series({nr: region_of_canton(c) for nr, c in canton.items()}, name="region")


def regional_elcom_reference(prices: pd.DataFrame, regions: pd.Series) -> pd.DataFrame:
    """ElCom reference values per Calliope region (median over the region's tariff rows, same definition as
    the national reference, load_data.elcom_reference_from_prices). prices as from fetch_elcom_price."""
    p = prices.copy()
    p["bfs_nr"] = p["municipality_id"].str.rsplit("/", n=1).str[-1].astype(int)
    p["region"] = p["bfs_nr"].map(regions)
    if p["region"].isna().any():
        raise ValueError(f"ElCom municipalities without region: {sorted(p.loc[p['region'].isna(), 'bfs_nr'].unique())}")
    rows = {r: {**elcom_reference_from_prices(g), "n_rows": len(g), "n_municipalities": g["bfs_nr"].nunique()}
            for r, g in p.groupby("region")}
    return pd.DataFrame(rows).T


def regional_population(statpop: pd.DataFrame, regions: pd.Series) -> pd.Series:
    """Population per Calliope region (sum over its municipalities)."""
    region = statpop["bfs_nr"].map(regions)
    if region.isna().any():
        raise ValueError(f"STATPOP municipalities without region: {sorted(statpop.loc[region.isna(), 'bfs_nr'])}")
    return statpop.groupby(region)["population"].sum().rename("population")


def region_coefficients(regions, overrides: dict) -> dict:
    """Coefficients per region: those of its language region (CANTON_LANGUAGE), or overrides[region] (TI:
    spatial.regional.ticino). Groups (DE-CH, FR-CH) still follow CANTON_LANGUAGE, so TI counts nationally only."""
    return {r: overrides.get(r, CANTON_LANGUAGE.get(r)) for r in regions}


def population_weights(population: pd.Series, exclude: list) -> pd.Series:
    """Population weights of the included regions, normalised to sum 1."""
    p = population.drop([r for r in exclude if r in population.index])
    return (p / p.sum()).rename("weight")


def _shares(capacity: pd.DataFrame) -> dict:
    """Technology and ownership shares of one region; 0 instead of NaN if a denominator is empty."""
    out = {**compute_technology_mix_shares(capacity), **compute_ownership_shares(capacity)}
    return {k: (0.0 if pd.isna(v) else float(v)) for k, v in out.items()}


def regional_attributes(nc_path: str, scenario_id: str, area: dict, national: pd.Series, cost_and_demand: tuple,
                        elcom: pd.DataFrame, eur_to_chf: float) -> pd.DataFrame:
    """Attributes of one scenario per Calliope region (rows), columns as in scenario_attributes_summary.
    national: the scenario's national attribute row (import_share, mellot_cost_change_pct and, for the
    comparison, relative_land of the national definition); cost_and_demand: load_scenario_cost_and_demand."""
    capacity = load_scenario_capacity(nc_path)
    land = compute_land_from_capacity(capacity, area).groupby("canton")["land_use_km2"].sum()
    rows = []
    for region in sorted(capacity["canton"].unique()):
        ref = elcom.loc[region, price_reference_columns(elcom)].astype(float).to_dict()
        rows.append({
            "scenario_id": scenario_id, "region": region, "language": CANTON_LANGUAGE.get(region),
            "transmission_change": TRANSMISSION_CHANGE,
            "relative_land": land.get(region, 0.0) / area[region],
            "import_share": national["import_share"],
            **_shares(capacity[capacity["canton"] == region]),
            "price_change": price_change_from_cost(*cost_and_demand, ref, eur_to_chf),
            "mellot_cost_change_pct": national["mellot_cost_change_pct"],
            "relative_land_national": national["relative_land"],
        })
    return pd.DataFrame(rows)


def regional_attribute_table(nc_by_scenario: dict, area: dict, national: pd.DataFrame, price_reference: pd.DataFrame,
                             eur_to_chf: float, cost_options: dict, import_share: dict = None) -> pd.DataFrame:
    """Regional attributes of several scenarios (rows: scenario x region): regional_attributes of each scenario with
    its system cost and demand (load_data.load_scenario_cost_and_demand with cost_options: cost_scale, cost_scope,
    cost_groups, power_fuel); import_share (scenario -> share) replaces the national import share (imports.definition
    other than electricity); import_share_balance = regional balance sensitivity. national: national attributes
    (index scenario_id); price_reference: regional ElCom values for the price formula."""
    from load_data import load_scenario_cost_and_demand
    frames = []
    for s, nc in nc_by_scenario.items():
        cost_and_demand = load_scenario_cost_and_demand(nc, **cost_options)
        a = regional_attributes(nc, s, area, national.loc[s], cost_and_demand, price_reference, eur_to_chf)
        if import_share is not None:
            a["import_share"] = import_share[s]
        a["import_share_balance"] = a["region"].map(regional_balance_import_share(nc))
        frames.append(a)
    return pd.concat(frames, ignore_index=True)


def regional_balance_import_share(nc_path: str) -> pd.Series:
    """Sensitivity: import share from the region's own electricity balance,
    max(0, consumption - generation) / consumption, with generation = electricity output of all
    non-transmission technologies and consumption = demand_elec plus sector coupling (as nationally)."""
    from load_data import get_ch_total_electricity_demand_techs, result_dataset
    ds = result_dataset(nc_path)
    prod = ds["carrier_prod"].sum("timesteps").to_pandas()
    con = ds["carrier_con"].sum("timesteps").to_pandas()
    demand_techs = get_ch_total_electricity_demand_techs(ds)
    loc = pd.Series(prod.index.str.split("::").str[0], index=prod.index)
    gen_mask = (prod.index.str.endswith(f"::{ELECTRICITY_CARRIER}") & ~prod.index.str.contains(f"::{TRANSMISSION_TECH}", regex=False)
                & ~loc.isin(FOREIGN_CODES))
    generation = prod[gen_mask].groupby(loc[gen_mask]).sum()
    demand = (-con.loc[demand_techs]).groupby(pd.Index([d.split("::")[0] for d in demand_techs])).sum()
    return ((demand - generation.reindex(demand.index).fillna(0.0)) / demand).clip(lower=0.0, upper=1.0)


def language_coefficients(betas_mean: dict, betas_samples: dict, language_weights: dict) -> tuple[dict, dict]:
    """Adds 'mixed' = language-weighted coefficients (draw by draw) to the per-language coefficients, for
    regions without own coefficients (TI sensitivity)."""
    mean, samples = dict(betas_mean), dict(betas_samples)
    first = betas_mean[LANGUAGE_GROUPS[0]].set_index("attribute")["beta_mean"]
    mean["mixed"] = pd.DataFrame({"attribute": first.index, "beta_mean": sum(
        w * betas_mean[l].set_index("attribute")["beta_mean"].loc[first.index] for l, w in language_weights.items()).to_numpy()})
    samples["mixed"] = {t: sum(w * betas_samples[l][t] for l, w in language_weights.items()) for t in betas_samples[LANGUAGE_GROUPS[0]]}
    return mean, samples


def regional_utilities(attributes: pd.DataFrame, weights: pd.Series, coefficient_of_region: dict, betas_mean: dict,
                       betas_samples: dict, scale: dict, mobile_mean, mobile_samples, mobile_share: float,
                       with_samples: bool = True) -> tuple:
    """Utility per included region (point estimate and posterior samples, coefficients
    coefficient_of_region[region] in betas_mean/betas_samples), aggregated with the population weights per
    language region and nationally. Returns (utilities, samples, region_points, region_samples) with
    utilities/samples in the format of utility.compute_regional_utilities (groups DE-CH, FR-CH, national).
    with_samples=False skips the posterior samples (point utilities only, e.g. for bisection)."""
    scenarios = attributes["scenario_id"].drop_duplicates().tolist()
    region_points, region_samples = {}, {}
    for region in weights.index:
        coef = coefficient_of_region[region]
        a = attributes[attributes["region"] == region].set_index("scenario_id").loc[scenarios]
        region_points[region] = pd.Series({s: compute_utility(r, betas_mean[coef], scale, mobile=mobile_mean,
                                                              mobile_share=mobile_share) for s, r in a.iterrows()})
        if with_samples:
            region_samples[region] = pd.DataFrame({s: compute_utility_samples(r, betas_samples[coef], scale,
                                                                              mobile_samples=mobile_samples,
                                                                              mobile_share=mobile_share) for s, r in a.iterrows()})
    groups = {g: [r for r in weights.index if CANTON_LANGUAGE.get(r) == g] for g in LANGUAGE_GROUPS}
    groups["national"] = list(weights.index)
    utilities = pd.DataFrame({"scenario_id": scenarios})
    samples = {}
    for g, members in groups.items():
        w = weights[members] / weights[members].sum()
        utilities[f"utility_{g.replace('-', '_')}"] = sum(w[r] * region_points[r] for r in members).loc[scenarios].to_numpy()
        if with_samples:
            samples[g] = sum(w[r] * region_samples[r] for r in members)
    return utilities, samples, region_points, region_samples


def regional_rankings(attributes: pd.DataFrame, utilities: pd.DataFrame, samples: dict, credible_interval: float,
                      interval_type: str) -> pd.DataFrame:
    """Rankings in the format of utility_rankings.csv (groups DE-CH, FR-CH, national)."""
    first = attributes.drop_duplicates("scenario_id")[["scenario_id", "mellot_cost_change_pct"]]
    return rankings_from_utilities(utilities, samples, [*LANGUAGE_GROUPS, "national"], first, credible_interval,
                                   interval_type)


def region_table(region_points: dict, region_samples: dict, weights: pd.Series, population: pd.Series,
                 coefficient_of_region: dict) -> pd.DataFrame:
    """Per region and scenario: utility (posterior mean coefficients), rank, P(rank 1), population, weight."""
    rows = []
    for region, u in region_points.items():
        ranks = rank_scenarios(u.rename("u").rename_axis("scenario_id").reset_index(), "u").set_index("scenario_id")["rank"]
        p1 = probability_rank1(region_samples[region])
        for s in u.index:
            rows.append({"region": region, "language": CANTON_LANGUAGE.get(region), "coefficients": coefficient_of_region[region],
                         "population": population[region], "weight": weights[region], "scenario_id": s,
                         "utility": u[s], "rank": int(ranks[s]), "p_rank1": p1[s]})
    return pd.DataFrame(rows)


def rank1_population_share(table: pd.DataFrame) -> pd.Series:
    """Population share (of the included regions) for which each scenario is rank 1 (posterior mean)."""
    first = table[table["rank"] == 1]
    return first.groupby("scenario_id")["weight"].sum().reindex(table["scenario_id"].unique(), fill_value=0.0)


def attribute_columns() -> list[str]:
    return list(ATTRIBUTE_COLUMN_TO_MODEL_TERM)


def with_shifted_reference(attributes: pd.DataFrame, cost_and_demand: dict, elcom: pd.DataFrame, eur_to_chf: float,
                           shift: float) -> pd.DataFrame:
    """Attributes with price_change recomputed for all regional reference prices shifted by the same amount
    (Rp./kWh); taxes/levies and grid usage of the regions unchanged."""
    a = attributes.copy()
    columns = [c for c in price_reference_columns(elcom) if c != "total_rp_kwh"]
    refs = {r: {**elcom.loc[r, columns].astype(float).to_dict(),
                "total_rp_kwh": float(elcom.loc[r, "total_rp_kwh"]) + shift} for r in a["region"].unique()}
    a["price_change"] = [price_change_from_cost(*cost_and_demand[s], refs[r], eur_to_chf) for s, r in zip(a["scenario_id"], a["region"])]
    return a


def regional_price_curve(attributes, cost_and_demand, elcom, eur_to_chf, shifts, rank_at) -> pd.DataFrame:
    """Rank, P(rank 1) and utility per group (DE-CH, FR-CH, national) over the common shift of all regional
    reference prices; rank_at(attributes) -> rankings (regional_rankings). Shift 0 is always included."""
    frames = []
    for shift in sorted(set(float(x) for x in shifts) | {0.0}):
        rk = rank_at(with_shifted_reference(attributes, cost_and_demand, elcom, eur_to_chf, shift)).set_index("scenario_id")
        for g in [*LANGUAGE_GROUPS, "national"]:
            t = g.replace("-", "_")
            frames.append(pd.DataFrame({"shift_rp_kwh": shift, "is_reference_year": shift == 0.0, "region": t,
                                        "scenario_id": rk.index, "rank": rk[f"rank_{t}"].to_numpy(),
                                        "p_rank1": rk[f"p_rank1_{t}"].to_numpy(), "utility": rk[f"utility_{t}"].to_numpy()}))
    return pd.concat(frames, ignore_index=True)


def regional_rank1_switches(attributes, cost_and_demand, elcom, eur_to_chf, curve, leaders_at, tolerance: float,
                            check_delta: float) -> pd.DataFrame:
    """Shifts at which the rank-1 scenario (posterior-mean utility) of a group changes, refined by bisection
    (sensitivity.bisect_change); leaders_at(attributes) -> {group: scenario on rank 1}, evaluated once per shift for
    all groups."""
    from sensitivity import bisect_change
    cache = {}

    def leader_at_shift(shift, tag):
        if shift not in cache:
            cache[shift] = leaders_at(with_shifted_reference(attributes, cost_and_demand, elcom, eur_to_chf, shift))
        return cache[shift][tag]

    rows = []
    grid = curve[~curve["is_reference_year"] | (curve["shift_rp_kwh"] == 0.0)]
    for tag in grid["region"].unique():
        leader = grid[(grid["region"] == tag) & (grid["rank"] == 1)].set_index("shift_rp_kwh")["scenario_id"].sort_index()
        items = list(leader.items())
        for (low, before), (high, after) in zip(items, items[1:]):
            if before == after:
                continue
            x, after = bisect_change(lambda shift: leader_at_shift(shift, tag), low, high, before, after, tolerance)
            row = {"region": tag, "switch_shift_rp_kwh": x, "scenario_before": before, "scenario_after": after}
            for side, shift in [("below", x - check_delta), ("above", x + check_delta)]:
                row[f"rank1_{side}"] = leader_at_shift(shift, tag)
            rows.append(row)
    return pd.DataFrame(rows, columns=["region", "switch_shift_rp_kwh", "scenario_before", "scenario_after", "rank1_below", "rank1_above"])


def with_scaled_cost(attributes: pd.DataFrame, cost_and_demand: dict, elcom: pd.DataFrame, eur_to_chf: float,
                     factor: float) -> pd.DataFrame:
    """Attributes with price_change recomputed for the system cost of all scenarios multiplied by factor
    (cost_and_demand: unscaled cost and demand); regional reference prices, taxes/levies and grid usage unchanged."""
    scaled = {s: (factor * cost, demand, end_use) for s, (cost, demand, end_use) in cost_and_demand.items()}
    return with_shifted_reference(attributes, scaled, elcom, eur_to_chf, 0.0)


def cost_scale_factors(entries: list, conversions: dict, eur_to_chf: float, rates: dict = None) -> dict:
    """Label -> factor on C_s for the entries of sensitivity.cost_scale_factors: numbers, or names of
    cost_scale_conversions (price-year conversions, relative to the pipeline's EUR/CHF rate eur_to_chf):
    hicp = index_to / index_from; chf_lik = eur_chf_from * lik_to / lik_from / eur_to_chf; exchange_rate = EUR/CHF
    rate of the conversion's year (rates: year -> rate) / eur_to_chf. The price formula uses C_s only in the product
    C_s * e, so a factor on C_s equals the same factor on the exchange rate e."""
    out = {}
    for entry in entries:
        if not isinstance(entry, str):
            out[str(float(entry))] = float(entry)
            continue
        c = conversions[entry]
        if c["method"] == "hicp":
            out[entry] = c["index_to"] / c["index_from"]
        elif c["method"] == "chf_lik":
            out[entry] = c["eur_chf_from"] * c["lik_to"] / c["lik_from"] / eur_to_chf
        elif c["method"] == "exchange_rate":
            if rates is None or int(c["year"]) not in rates:
                raise ValueError(f"no EUR/CHF rate for {entry} (year {c['year']})")
            out[entry] = rates[int(c["year"])] / eur_to_chf
        else:
            raise ValueError(f"unknown conversion method {c['method']!r} of {entry}")
    return out


def regional_cost_scale_curve(attributes, cost_and_demand, elcom, eur_to_chf, factors: dict, rank_at) -> pd.DataFrame:
    """Rank, P(rank 1) and utility per group (DE-CH, FR-CH, national) for each cost factor (label -> factor,
    cost_scale_factors); rank_at(attributes) -> rankings (regional_rankings)."""
    frames = []
    for label, factor in factors.items():
        rk = rank_at(with_scaled_cost(attributes, cost_and_demand, elcom, eur_to_chf, factor)).set_index("scenario_id")
        for g in [*LANGUAGE_GROUPS, "national"]:
            t = g.replace("-", "_")
            low, high = (next(c for c in rk.columns if c.startswith(f"utility_{t}_") and c.endswith(end))
                         for end in ("_low", "_high"))  # credible interval columns, e.g. utility_national_hdi96_low
            frames.append(pd.DataFrame({"cost_scale_factor": float(factor), "region": t, "scenario_id": rk.index,
                                        "rank": rk[f"rank_{t}"].to_numpy(), "p_rank1": rk[f"p_rank1_{t}"].to_numpy(),
                                        "utility": rk[f"utility_{t}"].to_numpy(), "cost_scale_label": label,
                                        "utility_interval_low": rk[low].to_numpy(),
                                        "utility_interval_high": rk[high].to_numpy()}))
    return pd.concat(frames, ignore_index=True)


def regional_cost_scale_switches(attributes, cost_and_demand, elcom, eur_to_chf, grid, leaders_at, tolerance: float,
                                 check_delta: float) -> pd.DataFrame:
    """Cost factors at which the rank-1 scenario (posterior-mean utility) of a group changes: rank 1 on the grid,
    each change narrowed down by bisection (sensitivity.bisect_change); leaders_at(attributes) -> {group: rank 1},
    evaluated once per factor for all groups."""
    from sensitivity import bisect_change
    cache = {}

    def at(factor, tag):
        if factor not in cache:
            cache[factor] = leaders_at(with_scaled_cost(attributes, cost_and_demand, elcom, eur_to_chf, factor))
        return cache[factor][tag]

    rows = []
    for tag in [g.replace("-", "_") for g in [*LANGUAGE_GROUPS, "national"]]:
        items = [(float(f), at(float(f), tag)) for f in grid]
        for (low, before), (high, after) in zip(items, items[1:]):
            if before == after:
                continue
            x, after = bisect_change(lambda f: at(f, tag), low, high, before, after, tolerance)
            rows.append({"region": tag, "switch_cost_scale_factor": x, "scenario_before": before,
                         "scenario_after": after, "rank1_below": at(x - check_delta, tag),
                         "rank1_above": at(x + check_delta, tag)})
    return pd.DataFrame(rows, columns=["region", "switch_cost_scale_factor", "scenario_before", "scenario_after",
                                       "rank1_below", "rank1_above"])


def load_regional_model(path_to_choice_model: str, mobile_share: float, language_weights: dict) -> dict:
    """Coefficients loaded once as keyword arguments of regional_utilities: per language region plus 'mixed'."""
    from load_data import (load_beta_partworths_mean, load_beta_partworths_samples, load_mobile_partworths_mean,
                           load_mobile_partworths_samples)
    from utility import load_attribute_scale
    mean = {l: load_beta_partworths_mean(path_to_choice_model, l) for l in LANGUAGE_GROUPS}
    samples = {l: load_beta_partworths_samples(path_to_choice_model, l) for l in LANGUAGE_GROUPS}
    mean, samples = language_coefficients(mean, samples, language_weights)
    return {"betas_mean": mean, "betas_samples": samples, "scale": load_attribute_scale(path_to_choice_model),
            "mobile_mean": load_mobile_partworths_mean(path_to_choice_model),
            "mobile_samples": load_mobile_partworths_samples(path_to_choice_model), "mobile_share": mobile_share}
