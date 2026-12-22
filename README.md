# Which winter-deficit strategy of Mellot et al. is preferred by Swiss citizens, as evaluated by the choice model of Tröndle et al.?

This repository contains the code of the semester project with this title. The workflow maps the Calliope results of the winter-deficit scenarios of Mellot et al. (2024) onto the attributes of the choice model of Tröndle et al. (2025) and predicts which scenario Swiss citizens would prefer. It produces all figures, tables and numbers of the results in the report.

- **Author:** Josua Müller
- **Supervision:** Dr. Tim Tröndle and Prof. Dr. Anthony Patt, Climate Policy Lab, ETH Zürich
- **Context:** Semester project, MSc Energy Science and Technology, ETH Zürich; report submitted on 23 December 2026
- **Repository:** https://github.com/muellerjo21/swiss-winter-deficit-choice-mapping-jm

## Research question

Which winter-deficit strategy of Mellot et al. is preferred by Swiss citizens, as evaluated by the choice model of Tröndle et al.?

## Method in short

1. **Scenarios.** The report evaluates eleven scenarios of Mellot et al. (2024):
   - nine strategies that limit net winter imports to 5 TWh: Alpine PV, Wind, Roof PV++, CHP, H2 Imports, S/CCGT (Fossil) + DACCS, S/CCGT (Ren. Methane), MIX and RE MIX;
   - the reference EP2050+;
   - EP2050+ (5 TWh constraint).

   The main weather year is 2016. The weather years 2017 and 2018 are sensitivities with ten scenarios each, because EP2050+ (5 TWh constraint) exists only for 2016.
2. **Choice model.** The choice model is the hierarchical Bayesian logit model of Tröndle et al. (2025). It is based on a survey in nine countries with 883 Swiss respondents. German-speaking Switzerland (DE-CH) and French-speaking Switzerland (FR-CH) have their own effects. The model provides 4,000 posterior draws.
3. **Attribute mapping.** For 23 Swiss regions, the Calliope results are turned into the eleven attributes of the survey:
   - change of the energy price per kWh compared with today's price;
   - import share of final energy;
   - land share;
   - transmission;
   - shares of wind, gas, biomass, coal and nuclear;
   - commercial and community ownership.
4. **Prediction.** The workflow computes the utility of every scenario in every region and posterior draw. It aggregates the regions with population weights to Switzerland, DE-CH and FR-CH, and reports:
   - ranks and the probability of rank 1;
   - 96 % highest density intervals;
   - pairwise choice probabilities.
5. **Robustness.** The workflow tests:
   - price parameters and attribute definitions;
   - the weather years;
   - the ownership assumption for wind;
   - renewable methane counted as biomass;
   - today's energy system (2024) as an additional alternative.

Chapter 3 of the report describes the method. Every parameter is in `config/default.yaml`, with its source in a comment.

## Repository structure

```
.
├── Snakefile              # workflow: all rules
├── rules/common.smk       # helper functions of the Snakefile
├── config/default.yaml    # all parameters, each with its source
├── environment.yaml       # environment that runs Snakemake (lock file: environment.osx-arm64.pin.txt)
├── envs/                  # conda environments of the rules (*.yaml) and their lock files (*.osx-arm64.pin.txt)
├── profiles/default/      # Snakemake profile: conda environments, one core
├── scripts/               # one script per rule, the sensitivity runs and standalone checks
├── src/                   # library code: attributes, price, utility, regional analysis, figures, maps
├── tests/                 # regression and consistency tests (rule test)
├── data/
│   ├── raw/               # input data (git-ignored, not in the repository)
│   └── processed/         # frozen reference results of the tests
├── docs/                  # data provenance, checks of the input files, results of the sensitivity runs,
│                          # texts of the pipeline map
├── report/                # Methods chapter, bibliography and template of the results chapter
│                          # (read by rule report_text and the tests)
├── LICENSE
└── build/                 # all results (created by the workflow, git-ignored)
```

## Installation

1. **Install conda** (Miniforge or Miniconda).
2. **Create and activate the environment that runs Snakemake** (Python 3.12, Snakemake 9.6.2):

       conda env create -f environment.yaml --no-default-packages
       conda activate swiss-winter-deficit

   - On Apple silicon (osx-arm64), you can install the exact package builds instead with `conda create -n swiss-winter-deficit --file environment.osx-arm64.pin.txt`.
   - Deactivate any Python virtual environment (e.g. `.venv`) first. Its `python` would shadow the environments of the rules.
3. **Rule environments.** Snakemake creates the environments of the rules (`envs/*.yaml`, with pinned versions) on the first run.
   - On osx-arm64, it installs the exact builds of the lock files `envs/*.osx-arm64.pin.txt`. These were written with `conda list --explicit` from the environments that produced the results of the report.
   - On other platforms, it solves the `.yaml` files.
4. **Input data.** Copy the input data into `data/raw/` (next section).

## Input data

The following files are **not in the repository**. The Calliope results, the choice models and the table of today's system are **not public**. The licence of the code does not cover any of these files. Senders, dates, sizes and checksums are in `docs/data_provenance.md`.

| File in `data/raw/` | Content | Origin |
|---|---|---|
| `<year>/<file>.nc` for 2016, 2017, 2018 | Calliope results of Mellot et al., one file per scenario and weather year (file names: `scenarios` in `config/default.yaml`) | record "Swiss-Calliope scenario results data" of A. Mellot, not yet published; access from the authors |
| `measured.nc` | posterior draws of the choice model (main model `measured_2026_languages`) | Tim Tröndle, Climate Policy Lab, November 2026 |
| `today_energy_system.csv` | today's Swiss energy system (energy statistics 2024), for the comparison with today | Adrien Mellot, December 2026 |
| `flache_der_schweiz_nach_kantonen_in_quadratkilometern.csv` | areas of the cantons | Statista |
| `choice-model-measured/measured.nc`, `choice-model-jan-2026.nc` | earlier versions of the choice model, only for the sensitivity runs (stage 2) | Climate Policy Lab; the published model of Tröndle et al. (2025) is on Zenodo, DOI 10.5281/zenodo.14501018 |

The workflow downloads the public data itself (rules `fetch_*`, completed years only):
- ElCom electricity tariffs and the municipality register (LINDAS);
- BFS STATPOP population and BFS language data (structural survey, language areas);
- the annual mean EUR/CHF rate of the ECB;
- swisstopo swissBOUNDARIES3D (release 2025-01, checked with SHA-256);
- the font Linux Libertine 5.3.0 (checked with a checksum).

## Reproducing the results

### Stage 1: main workflow

    snakemake all

This command:
- runs the analysis for the three weather years;
- writes all figures, tables and numbers of the report to `build/`;
- runs the tests (rule `test`).

The profile `profiles/default` uses the conda environments and one core. Add `--cores 4` to run jobs in parallel.

**Runtime:** about 4 minutes on one core of an Apple M5, when all inputs and environments are present. This was measured on 22 December 2026: 246 s for the 46 jobs of `all`, without the downloads. The first run takes longer, for two reasons:
- Snakemake creates the conda environments. This took 46 s here from a filled package cache, and takes longer when packages must be downloaded.
- The workflow downloads the public data.

The download rules are not repeated when the code changes. To fetch again on purpose, run `snakemake --forcerun <rule>`.

| Command | What it does | Runtime |
|---|---|---|
| `snakemake test --forcerun test` | runs the tests again (after `all`) | about 2 s |
| `snakemake pipeline_map` | interactive map of the workflow, `build/pipeline_map.html` (texts in German) | about 6 s |
| `snakemake dag` | rule graph as `build/dag.pdf` | a few seconds |
| `snakemake --list` | all rules | – |
| `snakemake clean` | removes `build/` | – |

The PDF figures are written without time stamps. Two runs with the same inputs give byte-identical figures.

### Stage 2: sensitivity runs (optional, outside `all`)

Table 4.4 and the other named sensitivities of the results come from `docs/sensitivity_summary.csv` and `docs/sensitivities/<year>/<variant>/`. These files are in the repository, so stage 1 reproduces the report without stage 2.

To recompute them, run:

    SNAKEMAKE=$(which snakemake) bash scripts/sensitivity_runs.sh       # optional: years, e.g. 2016
    <python> scripts/sensitivity_summary.py docs/sensitivity_summary.csv
    snakemake all

- `sensitivity_runs.sh` reruns the regional analysis once per variant and weather year with a `--config` override:
  - the variants: cost scope, reference price ±20 %, margin, import definition, taxes and levies, VAT, the earlier choice models, and public ownership of wind;
  - it copies the results to `docs/sensitivities/`;
  - it takes about 1 min per run, i.e. about 50 min for 17 runs per weather year and three years;
  - it needs all input data, including the two earlier choice models.
- `sensitivity_summary.py` needs pandas. Use the Python of the rules' default environment; `snakemake --list-conda-envs` shows its folder.
- The final `snakemake all` updates Table 4.4 and the numbers of the text.

## Figures and tables of the report

Figures are in `build/figures/pdf/` (PNG previews: `build/figures/preview/`). Tables are in `build/data/report/tables/`.

| Report | File in `build/` |
|---|---|
| Figure 3.1 | `figures/pdf/mellot_fig2_report_2016.pdf` |
| Figure 3.2 | `figures/pdf/language_regions_map.pdf` |
| Figure 3.3 | `figures/pdf/cost_vs_price_change_2016.pdf` |
| Figure 4.1 | `figures/pdf/choice_shares_report_2016.pdf` |
| Figure 4.2 | `figures/pdf/pairwise_report_2016.pdf` |
| Figure 4.3 | `figures/pdf/drivers_all_report_2016.pdf` |
| Figure 4.4 | `figures/pdf/mellot_fig2_drivers_report_2016.pdf` |
| Figure 4.5 | `figures/pdf/language_shares_report_2016.pdf` |
| Figure 4.6 | `figures/pdf/support_map_report_2016.pdf` |
| Figure 4.7 | `figures/pdf/weather_years_ranks.pdf` |
| Figure 4.8 | `figures/pdf/today_comparison_utility_B_2016.pdf` |
| Figure 4.9 | `figures/pdf/drivers_all_today_B_report_2016.pdf` |
| Figure 7.1 | `figures/pdf/utility_logit_2016.pdf` |
| Figure 7.2 | `figures/pdf/national_ranking_utility_2016.pdf` |
| Figure 7.3 | `figures/pdf/drivers_pairs_report_2016.pdf` |
| Figure 7.4 | `figures/pdf/drivers_lang_report_2016.pdf` |
| Figure 7.5 | `figures/pdf/regions_rank1_map_2016.pdf` |
| Figure 7.6 | `figures/pdf/fairness_regions_2016.pdf` |
| Table 4.1 | `data/report/tables/national_ranking_2016.tex` |
| Table 4.2 | `data/report/tables/regions_2016.tex` |
| Table 4.3 | `data/report/tables/fairness_2016.tex` |
| Table 4.4 | `data/report/tables/sensitivity_rank1_changes.tex` (from the results of stage 2) |
| Tables 7.2–7.7 | `data/report/tables/appendix_scenarios.tex` (2016, 2017, 2018: attributes and imports) |
| Tables 7.8–7.9 | `data/report/tables/today_comparison_attributes.tex` |
| Numbers in the text | `data/report/results_numbers.csv` (unit, rounding and source: `results_numbers.md`) |
| Section 4.8 (today's system) | `data/report/today_comparison_utilities.csv`, `today_comparison_pairs.csv`, `today_comparison_attributes.csv`; the contributions relative to the mean of the scenarios (Figure 4.9) are computed in `scripts/report_figures.py` from `today_comparison_drivers.csv` and `drivers_stacked.csv` |

Tables 3.1–3.3 and 7.1 are written in the text and are not workflow outputs.

Figures 4.8 and 4.9 show today's system with import variant B, which counts nuclear fuel as an import (`report.today_comparison.main_variant`). Figure 4.8 also shows variant A as an open marker. Tables 7.8 and 7.9 list both variants.

### Other outputs (not in the report)

- **`build/04_Results.tex`:** a draft of the results chapter. Rule `report_text` renders it from `report/04_Results_template.tex` with the numbers of `results_numbers.csv`. The final text of the report was written in Overleaf and differs from this draft; for example, the draft has no Section 4.8. The numbers of the report are in `build/data/report/results_numbers.csv`.
- **Slide figures:** `build/figures/pdf/*_slide*.pdf`, with PNG versions in `build/figures/png/`. They were made for the presentation.
- **Older report figures:** these are no longer in the report.
  - From rule `report_figures`: `national_ranking_2016`, `drivers_utility_difference_2016`, `drivers_shared_axis_2016`, `language_groups_2016` (also `_striped`), `drivers_stacked_2016`, `drivers_stacked_lang_2016`, `alpine_pv_support_map_2016` and `today_comparison_drivers_2016`.
  - The build figures `*_build.pdf` and `pairwise_national_2016.pdf` from rules `report_build_figures` and `report_language_figure`. The draft `build/04_Results.tex` includes them.
- **fig1–fig12 and figA1:** `build/figures/{png,pdf,svg}/fig*` are figures of the earlier analysis (national aggregate and regional analysis). They come from rules `make_plots`, `make_plots_regional`, `plot_pairwise`, `choice_maps`, `plot_sensitivity`, `plot_weather_years` and `language_map`. The tests use some of them.
- **Other result files:**
  - tables of the analysis in `build/data/`, e.g. `utility_rankings_regional.csv`, `regional/`, `weather/`, `report/`;
  - logs in `build/logs/`;
  - the test report `build/test-report.html`.

## Configuration

`config/default.yaml` is the only place for parameters. Every value has its source in a comment, and the code has no defaults of its own: a missing key stops the workflow with an error that names it. Change a switch there, or for one run with `--config`, e.g. `snakemake all --config 'price={"energy_surcharge": "by_carrier_2025"}'`.

| Key | Main analysis | Alternatives |
|---|---|---|
| `data.choice_model` | `measured_2026_languages` (corrected model, November 2026; language groups DE-CH and FR-CH) | `measured_2026` (earlier model, one coefficient set for Switzerland), `jan_2026` (model of January 2026) |
| `price.cost_scope` | `energy` (system cost over final energy; today's price 16.94 Rp./kWh) | `total`, `electricity`, `electricity_fuel` (electricity price variants with the ElCom reference price) |
| `price.energy_surcharge` | `constant_2025`: today's taxes, levies and grid fees over today's final energy, 7.74 Rp./kWh | `by_carrier_2025` (today's rate per end-use carrier), `electricity_only_2025` |
| `price.energy_vat` | 0.081 | `0` |
| `price.margin` | 0.10 | e.g. 0.2, 0.3 |
| `imports.definition` / `imports.denominator` | `electricity_fuels_diesel` / `final_energy` | `electricity`, `electricity_fuels` / `electricity` |
| `spatial.regional.ticino` | `de` (Ticino with the DE-CH coefficients) | `fr`, `mixed`, `exclude` |
| `weather_year` | 2016 | 2017, 2018 (all three are always compared, rule `weather_year_rankings`) |
| `report.today_comparison.main_variant` | `B` (nuclear fuel counted as import) | `A` (without nuclear fuel) |

## Tests

The rule `test` is part of `all`. It checks two things:
- It compares `build/` with the frozen reference results in `data/processed/` and checks the consistency of the results.
- It checks the template of the results chapter. Every `\ref` must be defined in the template or in `report/03_Methods.tex`, and every `\cite` key must be in `report/references.bib`.

The tests get their data from Snakemake, so they run within `snakemake all` (or again with `snakemake test --forcerun test`), not with a plain `pytest`.

## Standalone scripts

These scripts are not part of the workflow:
- **Checks of the input files:** `scripts/independent_check.py`, `scripts/weather_year_check.py` and `scripts/strategy_check.py`. Results are in `docs/independent_check.csv`, `docs/weather_year_check.csv` and `docs/strategy_check.csv`; the method is in `docs/data_provenance.md`.
- **`scripts/adjacent_pairs.py`:** neighbouring ranks and groups of tied ranks, written to `docs/adjacent_pairs.csv` and `docs/tie_groups.csv`. The tests compare the latter with the workflow.
- **`scripts/text_changes.py`:** lists the numbers and table rows that differ between two states of `results_numbers.csv`.

## Licence

The code is licensed under the MIT License (see `LICENSE`), © 2026 Josua Müller.

The licence does not cover the input data. They are not part of this repository and remain subject to the terms of their owners. This includes:
- the Calliope results of Mellot et al.;
- the choice model;
- the table of today's energy system;
- the canton areas;
- the data downloaded at run time.

swissBOUNDARIES3D is free geodata of swisstopo (open government data). It may be used with the attribution "© swisstopo", which the maps carry. The font Linux Libertine is under the SIL Open Font License; it is downloaded at run time.

## References

- Mellot, A., Moretti, C., Tröndle, T., Patt, A. (2024). Mitigating future winter electricity deficits: A case study from Switzerland. *Energy Conversion and Management*. DOI 10.1016/j.enconman.2024.118426.
- Tröndle, T., Mey, F., Lilliestam, J. (2025). Socially preferable and technically feasible: European citizens choose solar power and import independence over lower costs. *Energy Research & Social Science*. DOI 10.1016/j.erss.2025.104364.
