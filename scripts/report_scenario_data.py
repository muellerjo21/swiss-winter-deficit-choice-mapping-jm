"""Scenario data of the results chapter that the attribute tables do not contain, read from the Calliope result files
with the loaders of the pipeline (src/load_data.py):
- build/data/report/exposure.csv: per scenario and region of the main weather year, installed capacity (GW), land use
  (km2) and land share of the technology groups report.exposure_techs (alpine PV, open-field PV, wind, gas; gas has no
  capacity density and therefore no land);
- build/data/report/debug_imports.csv and .md (not for the thesis, for checking the import attribute): per scenario and weather
  year the annual net electricity import and the fuel imports (TWh), their sum, the final energy and the import share
  before and after clipping to [0, 1], with a flag where the share was clipped or a quantity is negative;
- build/data/report/mellot_fig2.csv (slide mellot_fig2): per scenario of the main weather year the electricity
  generation in Switzerland per technology, the fuel imports per carrier (TWh/a), the share of electrified building
  heat (%) and the winter imports, exports and net imports of electricity (TWh) of report.mellot_fig2, with the values
  of Mellot et al. (2024), Table 3 and Fig. 2 (checked)."""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(snakemake.scriptdir).parent / "src"))
from config import SCENARIO_DISPLAY_NAMES
from config import FOREIGN_CODES
from load_data import (compute_land_from_capacity, get_ch_import_carrier_techs, import_quantities, load_canton_area,
                       load_fuel_imports, load_scenario_capacity, load_scenario_system_cost, result_dataset)

GWH_PER_TWH = 1000.0


def exposure(nc_path: str, scenario: str, groups: dict, area: dict) -> pd.DataFrame:
    cap = load_scenario_capacity(nc_path)
    land = compute_land_from_capacity(cap, area)
    rows = []
    for region in sorted(cap["canton"].unique()):
        for group, techs in groups.items():
            c = cap[(cap["canton"] == region) & cap["tech"].isin(techs)]["capacity"].sum()
            l = land[(land["canton"] == region) & land["tech"].isin(techs)]["land_use_km2"].sum()
            rows.append({"scenario_id": scenario, "region": region, "group": group, "capacity_gw": float(c),
                         "land_km2": float(l), "land_share": float(l) / area[region]})
    return pd.DataFrame(rows)


def swiss_production(nc_path: str, carrier: str) -> pd.Series:
    """Annual carrier_prod of carrier per technology at the Swiss locations (GWh)."""
    prod = result_dataset(nc_path)["carrier_prod"].sum("timesteps").to_pandas()
    parts = prod.index.str.split("::", expand=True)
    df = pd.DataFrame({"loc": parts.get_level_values(0), "tech": parts.get_level_values(1),
                       "carrier": parts.get_level_values(2), "value": prod.values})
    df = df[~df["loc"].isin(FOREIGN_CODES) & (df["carrier"] == carrier)]
    return df.groupby("tech")["value"].sum()


def overview(nc_path: str, scenario: str, o: dict) -> list:
    """Rows (scenario_id, scenario, panel, item, value, mellot) of the slide mellot_fig2 (report.mellot_fig2)."""
    def row(panel, item, value, mellot=None):
        return {"scenario_id": scenario, "scenario": SCENARIO_DISPLAY_NAMES[scenario], "panel": panel, "item": item,
                "value": value, "mellot": mellot}
    electricity = swiss_production(nc_path, "electricity")
    rows = [row("generation_twh", g["label"], electricity.reindex(g["techs"]).fillna(0).sum() / GWH_PER_TWH)
            for g in o["generation"]]
    fuels = load_fuel_imports(nc_path, {f["tech"]: f["carrier"] for f in o["fuels"]})
    rows += [row("fuel_imports_twh", f["label"], fuels[f["tech"]] / GWH_PER_TWH) for f in o["fuels"]]
    table3 = o["mellot_table3"].get(scenario, {})
    rows.append(row("fuel_imports_twh", "Total", sum(fuels.values()) / GWH_PER_TWH, table3.get("fuel_imports_twh")))
    heat = swiss_production(nc_path, o["heat"]["carrier"])
    rows.append(row("heat_electrified_pct", "Electrified", 100 * heat.reindex(o["heat"]["electric"]).sum() / heat.sum(),
                    table3.get("heat_electrification_pct")))
    imp, exp = winter_trade(nc_path, o["winter_months"])
    rows += [row("winter_twh", "Imports", imp, table3.get("gross_winter_imports_twh")),
             row("winter_twh", "Exports", exp),
             row("winter_twh", "Net imports", imp - exp, o["winter_net_import_twh"].get(scenario))]
    return rows


def winter_trade(nc_path: str, months: list) -> tuple:
    """Electricity imports into and exports out of Switzerland over the cross-border lines in the winter months (TWh),
    as load_scenario_net_import, restricted to the time steps of the months."""
    ds = result_dataset(nc_path)
    lines = get_ch_import_carrier_techs(ds)
    winter = pd.DatetimeIndex(ds["timesteps"].values).month.isin(months)
    imp = ds["carrier_prod"].sel(loc_tech_carriers_prod=lines).sum("loc_tech_carriers_prod").values
    exp = abs(ds["carrier_con"].sel(loc_tech_carriers_con=lines)).sum("loc_tech_carriers_con").values
    return imp[winter].sum() / GWH_PER_TWH, exp[winter].sum() / GWH_PER_TWH


def debug_md(t: pd.DataFrame, labels: dict) -> str:
    cols = ["weather_year", "scenario", *labels.values(), "sum_twh", "final_energy_twh", "share_unclipped",
            "share_clipped", "flag"]
    lines = ["# Import attribute: quantities and clipping (debug, not for the thesis)", "",
             "Written by `scripts/report_scenario_data.py` (rule report_scenario_data). Annual sums at the Swiss "
             "locations in TWh; share = sum / final energy (imports.definition electricity_fuels_diesel, denominator "
             "final energy), clipped to [0, 1] in the choice model. Flag: `clipped` where the unclipped share lies "
             "outside [0, 1], `negative: <quantity>` where a quantity is negative (net export).", "",
             "| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, r in t.iterrows():
        cells = [str(r["weather_year"]), r["scenario"]]
        cells += [f"{r[c]:.3f}" for c in [*labels.values(), "sum_twh", "final_energy_twh"]]
        cells += [f"{100 * r['share_unclipped']:.2f} %", f"{100 * r['share_clipped']:.2f} %", r["flag"] or ""]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    p = snakemake.params
    area = load_canton_area(snakemake.input.canton_area)
    main = [exposure(nc, s, p.exposure_techs, area) for s, nc in zip(p.main_scenarios, snakemake.input.main_files)]
    pd.concat(main, ignore_index=True).to_csv(snakemake.output.exposure, index=False)
    o = p.mellot_fig2
    for f in o["fuels"]:                        # carriers of the fuel import technologies as in imports
        f["carrier"] = {**p.fuel_techs, **p.diesel_techs}[f["tech"]]
    ov = pd.DataFrame([r for s, nc in zip(p.main_scenarios, snakemake.input.main_files) for r in overview(nc, s, o)])
    checked = ov.dropna(subset=["mellot"])
    dev = (checked["value"] - checked["mellot"]).abs()
    if (dev > o["tolerance"]).any():
        raise ValueError(f"mellot_fig2 differs from Mellot et al.:\n{checked[dev > o['tolerance']]}")
    ov.to_csv(snakemake.output.mellot_fig2, index=False)

    labels = {"net_electricity_import_gwh": "net_electricity_twh",
              **{f"{t}_gwh": f"{t.removeprefix('import_')}_twh" for t in {**p.fuel_techs, **p.diesel_techs}}}
    rows = []
    for (year, scenario), nc in zip(p.year_scenarios, snakemake.input.all_files):
        q = import_quantities(nc, p.fuel_techs, p.diesel_techs, "final_energy")
        row = {"weather_year": year, "scenario_id": scenario, "scenario": SCENARIO_DISPLAY_NAMES[scenario]}
        row.update({out: q[key] / GWH_PER_TWH for key, out in labels.items()})
        row["sum_twh"] = sum(row[out] for out in labels.values())
        row["final_energy_twh"] = q["final_energy_gwh"] / GWH_PER_TWH
        row["share_unclipped"] = q["import_share_electricity_fuels_diesel_unclipped"]
        row["share_clipped"] = q["import_share_electricity_fuels_diesel"]
        flags = [f"negative: {out.removesuffix('_twh')}" for out in labels.values() if row[out] < 0]
        if not 0 <= row["share_unclipped"] <= 1:
            flags.insert(0, "clipped")
        row["flag"] = "; ".join(flags)
        row["system_cost_meur"] = load_scenario_system_cost(nc)     # for the cost change per weather year
        rows.append(row)
    debug = pd.DataFrame(rows).sort_values(["weather_year", "scenario"])
    debug.to_csv(snakemake.output.debug_csv, index=False)
    Path(snakemake.output.debug_md).write_text(debug_md(debug, labels))
