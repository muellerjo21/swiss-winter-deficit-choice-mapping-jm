"""Sensitivity of the regional main analysis to the Calliope system cost: all system costs C_s multiplied by a common
factor (e.g. a price-year conversion); rank and P(rank 1) per factor and the factors at which rank 1 changes
(src/regional.py)."""
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(snakemake.scriptdir).parent / "src"))
from config import GROUP_TAGS, LANGUAGE_REGION_WEIGHTS
from load_data import load_scenario_cost_and_demand, scope_reference_table
from regional import (cost_scale_factors, load_regional_model, population_weights, region_coefficients,
                      regional_cost_scale_curve, regional_cost_scale_switches, regional_rankings, regional_utilities)
from sensitivity import reference_price_grid


def sweep(path_to_attributes, path_to_population, path_to_elcom, path_to_eur_chf, paths_to_rates, paths_to_nc,
          scenario_ids,
          path_to_choice_model, exclude, coefficient_overrides, factors, conversions, search, tolerance, check_delta,
          mobile_share, credible_interval, interval_type, cost_scope, cost_groups, power_fuel, energy_reference, margin, path_to_curve, path_to_switches):
    attributes = pd.read_csv(path_to_attributes)
    population = pd.read_csv(path_to_population).set_index("region")["population"]
    elcom = scope_reference_table(pd.read_csv(path_to_elcom).set_index("region"), cost_scope, energy_reference, margin)
    eur_to_chf = json.loads(Path(path_to_eur_chf).read_text())["eur_to_chf"]
    cost_and_demand = {s: load_scenario_cost_and_demand(p, 1.0, cost_scope, cost_groups, power_fuel)
                       for s, p in zip(scenario_ids, paths_to_nc)}  # unscaled
    model = load_regional_model(path_to_choice_model, mobile_share, LANGUAGE_REGION_WEIGHTS)
    weights = population_weights(population, exclude)
    coefficients = region_coefficients(population.index, coefficient_overrides)

    def rank_at(a):
        u, s, _, _ = regional_utilities(a, weights, coefficients, **model)
        return regional_rankings(a, u, s, credible_interval, interval_type)

    def leaders_at(a):
        """Scenario on rank 1 (posterior-mean utility) per group, one evaluation for all groups."""
        u, _, _, _ = regional_utilities(a, weights, coefficients, **model, with_samples=False)
        u = u.set_index("scenario_id")
        return {tag: u[f"utility_{tag}"].idxmax() for tag in GROUP_TAGS}

    rates = {int(r["year"]): r["eur_to_chf"] for r in (json.loads(Path(f).read_text()) for f in paths_to_rates)}
    factors = cost_scale_factors(factors, conversions, eur_to_chf, rates)
    regional_cost_scale_curve(attributes, cost_and_demand, elcom, eur_to_chf, factors, rank_at).to_csv(
        path_to_curve, index=False)
    grid = reference_price_grid(search["start"], search["stop"], search["step"])
    regional_cost_scale_switches(attributes, cost_and_demand, elcom, eur_to_chf, grid, leaders_at, tolerance,
                                 check_delta).to_csv(path_to_switches, index=False)


if __name__ == "__main__":
    p = snakemake.params
    sweep(snakemake.input.attributes, snakemake.input.population, snakemake.input.elcom, snakemake.input.eur_chf,
          list(snakemake.input.rates), list(snakemake.input.nc), p.scenario_ids, snakemake.input.choice_model, p.exclude,
          p.coefficient_overrides, p.factors, p.conversions, p.search,
          p.tolerance, p.check_delta, p.mobile_share, p.credible_interval, p.interval_type, p.cost_scope, p.cost_groups, p.power_fuel, p.energy_reference, p.margin,
          snakemake.output.curve,
          snakemake.output.switches)
