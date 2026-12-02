"""Scenario data of the results chapter that the attribute tables do not contain, read from the Calliope result files
with the loaders of the pipeline (src/load_data.py):
- build/data/report/exposure.csv: per scenario and region of the main weather year, installed capacity (GW), land use
  (km2) and land share of the technology groups report.exposure_techs (alpine PV, open-field PV, wind, gas; gas has no
  capacity density and therefore no land);
- build/data/report/debug_imports.csv and .md (not for the thesis, for checking the import attribute): per scenario and weather
  year the annual net electricity import and the fuel imports (TWh), their sum, the final energy and the import share
  before and after clipping to [0, 1], with a flag where the share was clipped or a quantity is negative."""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(snakemake.scriptdir).parent / "src"))
from config import SCENARIO_DISPLAY_NAMES
from load_data import (compute_land_from_capacity, import_quantities, load_canton_area, load_scenario_capacity,
                       load_scenario_system_cost)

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
