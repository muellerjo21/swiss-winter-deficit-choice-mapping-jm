"""Additional comparison "Today (2024)" (config report.today_comparison): today's energy system as one more alternative
next to the scenarios of the regional main analysis (weather year of the main analysis, same posterior draws); the main
results stay unchanged. The scenarios of options extra_scenarios (left out by excluded_scenarios) are included again:
their regional attributes are computed as in rule regional_attributes (src/regional.regional_attribute_table), checked
by recomputing the other scenarios, which must equal regional_attributes.csv. All scenarios must keep the utilities of
the main analysis (utility_rankings_regional.csv) and utility and rank of options reference_rankings (run with all
scenarios).

Attributes of Today, with the formulas and mappings of the scenarios (src/load_data.py):
- capacities (GW, national): options capacity_gw, the CHP capacity chp_gw split over chp_techs by their electricity
  production (carrier_flow of the table), table_techs from the section installed_capacity, scenario_techs (hydropower)
  from the scenarios of Mellot et al. (must be identical in all of them);
- sources and ownership: compute_technology_mix_shares / compute_ownership_shares with attributes.source and
  attributes.ownership; land: capacity / capacity density over the national area;
- import share: (net electricity import + imported fuels [+ nuclear fuel]) / final energy, clipped to [0, 1]; final
  energy as load_scenario_final_energy (demand_elec + heat demands + energy into the vehicles);
- price_change and transmission_change from the options.
Only national values exist: the national attributes are used in all regions.

Outputs (prefix today_comparison_):
- capacity.csv: capacities of Today with source, owner and the WASTA values for the comparison;
- attributes.csv: one row per import variant: final energy and imports by carrier, all attributes, national utility
  (posterior mean, credible interval), rank and P(rank 1) among the scenarios plus Today;
- utilities.csv: national utility, interval, rank and P(rank 1) of all alternatives per variant;
- pairs.csv: national share choosing Today over each scenario, with credible interval (as pairwise_regional);
- drivers.csv: contributions of the attribute groups of the driver figure (make_graphics.CONTRIBUTION_GROUPS, nuclear
  share separately) to U(Today) - U(report.reference_scenario), Switzerland, posterior-mean coefficients;
- tables/today_comparison_attributes.tex: attribute table (as the appendix table) and imports by carrier."""
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(snakemake.scriptdir).parent / "src"))
from checks import check_technology_mapping
from config import (CANTON_MERGES, CAPACITY_DENSITY_GW_PER_KM2, DEMAND_ELECTRICITY_TECH, DEMAND_TECH_PREFIX,
                    HEAT_DEMAND_TECHS, LANGUAGE_REGION_WEIGHTS, MELLOT_COST_CHANGE_PCT, OWNERSHIP_EXCLUDED_TECHS,
                    OWNERSHIP_MAPPING,
                    PV_REFERENCE_TECHS, SCENARIO_DISPLAY_NAMES, SOURCE_EXCLUDED_TECHS, TECH_SOURCE_MAPPING,
                    TRANSPORT_MARKER)
from intervals import credible_interval
from load_data import (RELATIVE_LAND_DEFINITIONS, compute_ownership_shares, compute_technology_mix_shares,
                       load_canton_area, load_scenario_capacity, national_import_share, scope_reference_table)
from make_graphics import CONTRIBUTION_GROUPS, regional_contributions
from regional import (load_regional_model, population_weights, region_coefficients, regional_attribute_table,
                      regional_utilities)
from report import contribution_differences, pairwise_choice, tex_text
from utility import probability_rank1

p = snakemake.params
inp = snakemake.input
out = snakemake.output
o = p.options
TODAY, REF = o["id"], p.reference


def rows_of(table: pd.DataFrame, section: str, **match) -> pd.DataFrame:
    """Rows of one section of the table (other columns matched exactly)."""
    d = table[table["section"] == section]
    for column, x in match.items():
        d = d[d[column] == x]
    return d


def value(d: pd.DataFrame, technology: str, unit: str = "GWh") -> float:
    """The one value of a technology, in the expected unit."""
    r = d[d["technology"] == technology]
    if len(r) != 1 or r["unit"].iloc[0] != unit:
        raise ValueError(f"{technology}: {len(r)} rows instead of 1 or unit other than {unit}: {r['unit'].tolist()}")
    return float(r["value"].iloc[0])


table = pd.read_csv(inp.table)

# --- capacities ------------------------------------------------------------------------------------------------------
installed = rows_of(table, "installed_capacity")
electricity = rows_of(table, "carrier_flow", carrier="electricity", direction="production")
chp_elec = pd.Series({t: value(electricity, t) for t in o["chp_techs"]})
scenario_cap = pd.DataFrame({s: load_scenario_capacity(nc).groupby("tech")["capacity"].sum()
                             for s, nc in zip(p.scenario_ids, inp.nc)}).reindex(o["scenario_techs"])
if scenario_cap.isna().any().any() or not np.allclose(scenario_cap.to_numpy(), scenario_cap.iloc[:, [0]].to_numpy()):
    raise ValueError(f"capacities of {o['scenario_techs']} differ between the scenarios:\n{scenario_cap}")
capacity = pd.DataFrame(
    [{"tech": t, "capacity": value(installed, t, "GW"), "origin": "table installed_capacity"} for t in o["table_techs"]]
    + [{"tech": t, "capacity": float(c), "origin": "config capacity_gw"} for t, c in o["capacity_gw"].items()]
    + [{"tech": t, "capacity": o["chp_gw"] * e / chp_elec.sum(), "origin": f"chp_gw split by electricity ({e:.1f} GWh)"}
       for t, e in chp_elec.items()]
    + [{"tech": t, "capacity": float(scenario_cap.loc[t].iloc[0]), "origin": "scenarios of Mellot et al."}
       for t in o["scenario_techs"]])
if capacity["tech"].duplicated().any():
    raise ValueError(f"technologies given twice: {capacity.loc[capacity['tech'].duplicated(), 'tech'].tolist()}")
check_technology_mapping(capacity["tech"].tolist(), {
    "ownership mapping": (OWNERSHIP_MAPPING, OWNERSHIP_EXCLUDED_TECHS),
    "source mapping (incl. PV reference)": (list(TECH_SOURCE_MAPPING) + PV_REFERENCE_TECHS, SOURCE_EXCLUDED_TECHS),
}, "report.today_comparison")
capacity.assign(source=capacity["tech"].map(TECH_SOURCE_MAPPING).fillna(
                    capacity["tech"].map(lambda t: "solar (reference)" if t in PV_REFERENCE_TECHS else "excluded")),
                owner=capacity["tech"].map(OWNERSHIP_MAPPING),
                wasta_2024_gw=capacity["tech"].map(o["wasta_2024_gw"])).rename(
    columns={"capacity": "capacity_gw"}).to_csv(out.capacity, index=False)

# --- attributes ------------------------------------------------------------------------------------------------------
area = load_canton_area(inp.canton_area)
national_area = sum(v for c, v in area.items() if c not in CANTON_MERGES)
land_km2 = sum(c / CAPACITY_DENSITY_GW_PER_KM2[t] for t, c in zip(capacity["tech"], capacity["capacity"])
               if t in CAPACITY_DENSITY_GW_PER_KM2)
shares = {**compute_technology_mix_shares(capacity), **compute_ownership_shares(capacity)}

demand = rows_of(table, "final_demand", direction="consumption")
consumption = table[(table["section"] == "carrier_flow") & (table["direction"] == "consumption")]
vehicles = consumption[consumption["technology"].str.contains(TRANSPORT_MARKER, regex=False)
                       & ~consumption["technology"].str.startswith(DEMAND_TECH_PREFIX)]
if (vehicles["unit"] != "GWh").any():
    raise ValueError("energy into the vehicles not in GWh")
final = {"final_electricity_gwh": value(demand, DEMAND_ELECTRICITY_TECH),
         "final_heat_gwh": sum(value(demand, t) for t in HEAT_DEMAND_TECHS),
         "final_transport_gwh": float(vehicles["value"].sum())}
final["final_energy_gwh"] = sum(final.values())

supply = rows_of(table, "fuel_supply")
fuels = {t: value(supply, t) for t in o["imported_fuels"]}
fuel_carrier = dict(zip(supply["technology"], supply["carrier"]))
imports = {"net_electricity_import_gwh": value(supply, o["electricity_import"]) - value(supply, o["electricity_export"]),
           **{f"{t}_gwh": v for t, v in fuels.items()},
           "nuclear_fuel_gwh": value(rows_of(table, "primary_energy_supply", carrier=o["nuclear_fuel"]).assign(
               technology=o["nuclear_fuel"]), o["nuclear_fuel"])}

base = {"transmission_change": float(o["transmission_change"]), "relative_land": land_km2 / national_area,
        "price_change": float(o["price_change"]), **shares}
variants = {}
for v, spec in o["import_variants"].items():
    total = imports["net_electricity_import_gwh"] + sum(fuels.values()) + (imports["nuclear_fuel_gwh"] if spec["nuclear_fuel"] else 0.0)
    variants[v] = {"variant": v, "label": spec["label"], "land_km2": land_km2, "national_area_km2": national_area,
                   **final, **imports, "nuclear_fuel_counted": bool(spec["nuclear_fuel"]), "imports_total_gwh": total,
                   "import_share_unclipped": total / final["final_energy_gwh"],
                   **base, "import_share": min(1.0, max(0.0, total / final["final_energy_gwh"]))}

# --- utilities -------------------------------------------------------------------------------------------------------
model = load_regional_model(inp.choice_model, p.mobile_share, LANGUAGE_REGION_WEIGHTS)
weights = population_weights(pd.read_csv(inp.population).set_index("region")["population"], p.exclude)
coefficients = region_coefficients(weights.index, p.coefficient_overrides)
main = pd.read_csv(inp.attributes)
reference = pd.read_csv(inp.rankings).set_index("scenario_id")              # main analysis
reference_all = pd.read_csv(inp.reference_rankings).set_index("scenario_id")  # run with all scenarios


def scenario_attributes(nc_by_scenario: dict) -> pd.DataFrame:
    """Regional attributes as rule regional_attributes: national land and import share as compute_all_attributes
    (the only national values the regional table takes), regional ElCom reference values, same cost options."""
    national = pd.DataFrame({s: {"relative_land": RELATIVE_LAND_DEFINITIONS[p.land_definition](nc, area),
                                 "import_share": national_import_share(nc, p.imports),
                                 "mellot_cost_change_pct": MELLOT_COST_CHANGE_PCT[s]}
                             for s, nc in nc_by_scenario.items()}).T
    reference_prices = scope_reference_table(pd.read_csv(inp.elcom).set_index("region"), p.cost_options["cost_scope"],
                                             p.energy_reference, p.margin)
    eur_to_chf = json.loads(Path(inp.eur_chf).read_text())["eur_to_chf"]
    return regional_attribute_table(nc_by_scenario, area, national, reference_prices, eur_to_chf, p.cost_options)


extra = scenario_attributes({**dict(zip(p.scenario_ids, inp.nc)), **dict(zip(o["extra_scenarios"], inp.extra_nc))})
rebuilt = extra[extra["scenario_id"].isin(p.scenario_ids)].set_index(["scenario_id", "region"]).sort_index()
pd.testing.assert_frame_equal(rebuilt[main.columns[2:]], main.set_index(["scenario_id", "region"]).sort_index(),
                              check_exact=False, rtol=0, atol=1e-12)    # recomputation reproduces regional_attributes
main = pd.concat([main, extra[extra["scenario_id"].isin(o["extra_scenarios"])][main.columns]], ignore_index=True)
attribute_columns = [c for c in main.columns if c in base or c == "import_share"]
groups = [(label, terms) for label, terms in CONTRIBUTION_GROUPS]          # driver figure, nuclear share separately
groups = [g for label, terms in groups for g in (
    [("Nuclear share", ["source_nuclear"]), (label.replace("nuclear, ", ""), [t for t in terms if t != "source_nuclear"])]
    if "source_nuclear" in terms else [(label, terms)])]
group_labels = [label for label, _ in groups]
attr_rows, util_rows, pair_rows, driver_rows = [], [], [], []
for v, row in variants.items():
    regions = main.drop_duplicates("region")[["region", "language"]]
    today = regions.assign(scenario_id=TODAY, **{c: row[c] for c in attribute_columns}, mellot_cost_change_pct=np.nan,
                           relative_land_national=row["relative_land"], import_share_balance=np.nan)
    attrs = pd.concat([main, today[main.columns]], ignore_index=True)
    u, samples, points, region_samples = regional_utilities(attrs, weights, coefficients, **model)
    u = u.set_index("scenario_id")["utility_national"]
    rank = u.rank(ascending=False, method="first").astype(int)
    # the scenarios keep the utilities of the main analysis and utility and rank of the run with all scenarios
    scen = u.drop(TODAY)
    diff = max((scen.loc[reference.index] - reference["utility_national"]).abs().max(),
               (scen - reference_all.loc[scen.index, "utility_national"]).abs().max())
    if diff > 1e-12 or set(scen.index) != set(reference_all.index):
        raise ValueError(f"utilities of the scenarios differ from the reference rankings (max diff {diff})")
    if not (scen.rank(ascending=False, method="first").astype(int).loc[reference_all.index]
            == reference_all["rank_national"]).all():
        raise ValueError("ranks of the scenarios differ from the reference rankings")
    p1 = probability_rank1(samples["national"])
    for s in u.index:
        lo, hi = credible_interval(samples["national"][s], p.credible_interval, p.interval_type)
        util_rows.append({"variant": v, "scenario_id": s, "name": o["name"] if s == TODAY else SCENARIO_DISPLAY_NAMES[s],
                          "utility": u[s], "utility_sample_mean": float(samples["national"][s].mean()),
                          "utility_low": lo, "utility_high": hi, "rank": rank[s], "p_rank1": p1[s],
                          "rank_without_today": np.nan if s == TODAY else int(reference_all.loc[s, "rank_national"])})
    lo, hi = credible_interval(samples["national"][TODAY], p.credible_interval, p.interval_type)
    summary = {"utility": u[TODAY], "utility_low": lo, "utility_high": hi, "rank": rank[TODAY], "n_alternatives": len(u),
               "p_rank1": p1[TODAY]}
    for b in scen.sort_values(ascending=False).index:
        pc = pairwise_choice(region_samples, weights, TODAY, b, p.credible_interval, p.interval_type)
        pair_rows.append({"variant": v, "scenario_1": TODAY, "scenario_2": b, "name_2": SCENARIO_DISPLAY_NAMES[b], **pc})
    attr_rows.append({**row, **summary})
    # contributions to U(Today) - U(reference), Switzerland; the total must equal the utility difference
    contrib = regional_contributions(attrs, weights, inp.choice_model, p.mobile_share, coefficients, groups)["national"]
    contrib["total"] = contrib.sum(axis=1)
    terms = regional_contributions(attrs, weights, inp.choice_model, p.mobile_share, coefficients,
                                   [(t, [t]) for _, ts in groups for t in ts])["national"]
    d = contribution_differences(contrib.rename_axis("scenario_id").reset_index(), REF, [TODAY], group_labels)
    d_terms = (terms.loc[TODAY] - terms.loc[REF]).add_prefix("term_")
    if abs(d["total"].iloc[0] - (u[TODAY] - u[REF])) > 1e-9:
        raise ValueError(f"contributions ({d['total'].iloc[0]}) do not add up to the utility difference ({u[TODAY] - u[REF]})")
    driver_rows.append({"variant": v, "label": row["label"], "reference": REF, **d.iloc[0].drop("scenario_id"),
                        **d_terms})

pd.DataFrame(attr_rows).to_csv(out.attributes, index=False)
pd.DataFrame(util_rows).to_csv(out.utilities, index=False)
pd.DataFrame(pair_rows).to_csv(out.pairs, index=False)
pd.DataFrame(driver_rows).to_csv(out.drivers, index=False)


# --- LaTeX table (as the appendix tables of report_numbers) ----------------------------------------------------------
def cell(x, decimals: int, signed: bool = False) -> str:
    """Thousands separator ', sign for signed values, negative numbers in math mode."""
    text = (f"{x:+,.{decimals}f}" if signed else f"{x:,.{decimals}f}").replace(",", "'")
    if re.fullmatch(r"[+-]0\.?0*", text):
        text = text[1:]
    return f"${text}$" if text.startswith(("-", "+")) else text


def table_env(head: list, rows: list, align: str, caption: str, label: str) -> str:
    return "\n".join(["\\begin{table}[htbp]", "  \\centering", "  \\footnotesize",
                      f"  \\setlength{{\\tabcolsep}}{{{p.tabcolsep}pt}}", f"  \\begin{{tabular}}{{@{{}}{align}@{{}}}}",
                      "  \\toprule", *("  " + h for h in head), "  \\midrule", *("  " + " & ".join(r) + " \\\\" for r in rows),
                      "  \\bottomrule", "  \\end{tabular}", f"  \\caption{{{caption}}}", f"  \\label{{{label}}}",
                      "\\end{table}", ""])


def share_cell(r) -> str:
    text = cell(100 * r["import_share"], 1)
    return text + (f" ({cell(100 * r['import_share_unclipped'], 1)})"
                   if abs(r["import_share"] - r["import_share_unclipped"]) > 1e-12 else "")


name = lambda r: tex_text(f"{o['name']}, {r['variant']}: {r['label']}")          # noqa: E731
rows_a = [[name(r), cell(r["final_energy_gwh"] / 1e3, 2), cell(100 * r["price_change"], 1, True),
           cell(100 * r["relative_land"], 2), *(cell(100 * r[c], 1) for c in ("source_wind", "source_gas",
           "source_biomass", "source_nuclear", "ownership_commercial", "ownership_community")), share_cell(r),
           cell(r["utility"], 3), f"{r['rank']}"] for r in attr_rows]
fuel_labels = [tex_text(fuel_carrier[t].replace("_", " ").capitalize()) for t in fuels]
rows_b = [[name(r), cell(r["net_electricity_import_gwh"] / 1e3, 2), *(cell(r[f"{t}_gwh"] / 1e3, 2) for t in fuels),
           cell(r["nuclear_fuel_gwh"] / 1e3, 2) if r["nuclear_fuel_counted"] else "--",
           cell(r["imports_total_gwh"] / 1e3, 2), cell(r["final_energy_gwh"] / 1e3, 2), share_cell(r)] for r in attr_rows]
n = attr_rows[0]["n_alternatives"]
head_a = ["Variant & Final & Price & Land & Wind & Gas & Bio- & Nuclear & Owner & Owner & Import & Utility & Rank \\\\",
          " & energy & change & & & & mass & & comm. & commun. & share & & \\\\",
          " & [TWh] & [\\%] & [\\%] & [\\%] & [\\%] & [\\%] & [\\%] & [\\%] & [\\%] & [\\%] & [--] & [--] \\\\"]
head_b = [" & ".join(["Variant", "Electricity", *fuel_labels, "Nuclear", "Total", "Final", "Import"]) + " \\\\",
          " & ".join(["", "(net)", *[""] * len(fuels), "fuel", "", "energy", "share"]) + " \\\\",
          " & ".join(["", *["[TWh]"] * (len(fuels) + 4), "[\\%]"]) + " \\\\"]
tex_name = tex_text(o["name"])
Path(out.table).write_text(
    "% Tables of the comparison with today's system, generated by scripts/today_comparison.py (rule today_comparison). "
    "Needs booktabs.\n\n"
    + table_env(head_a, rows_a, "l" + "r" * 12, (
        f"Attributes of {tex_name} and its national ranking among the {n - 1} scenarios plus "
        f"{tex_name}, weather year {p.weather_year}, same posterior draws. Price change: 0, today's price is the "
        f"reference. Capacities at the end of 2024, national shares used in all regions. Import share: imports over "
        f"final energy, as for the scenarios; values before the limit to 0 to 100\\,\\% in brackets. Utility: posterior "
        f"mean for Switzerland."), "tab:today_comparison_attributes")
    + "\n" + table_env(head_b, rows_b, "l" + "r" * (len(fuels) + 5), (
        f"Annual imports of {tex_name} by carrier (2024). Electricity: import minus export; negative values are net "
        f"exports. Nuclear fuel: primary energy of nuclear power, counted only in variant B."),
        "tab:today_comparison_imports"))
for r in attr_rows:
    print(f"{r['variant']}: import share {r['import_share']:.4f} (unclipped {r['import_share_unclipped']:.4f}), "
          f"utility {r['utility']:.4f}, rank {r['rank']}/{r['n_alternatives']}")
