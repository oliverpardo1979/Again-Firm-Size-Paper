# Replication

## Current Data and Results

The manuscript uses the main-job income definition adopted on October 21, 2026
and restricts the analysis to seven harmonized categories of status in employment. Earlier replication notes are retained in
[HISTORICAL_REPLICATION.md](HISTORICAL_REPLICATION.md). Their numerical results
refer to earlier data definitions and must not be read as current estimates.

In the manuscript, `industry` corresponds to the survey field `sector`.
A `region` is a Colombian department or Bogotá, identified by `depto`.
The stored clustering label `Sector-department` denotes an industry-region intersection.

The current sample includes all twelve months in 2008-2019 and 2021-2025,
workers aged 15-120, positive observed main-job income, positive usual weekly
hours in the main job (at most 168), positive weights, and complete controls.
The seven harmonized codes are 1–5, 8, and 9. They cover private-sector
employees, government employees, domestic workers, own-account workers,
employers, day laborers, and other workers. Codes 6 and 7, the two unpaid
categories, are excluded before the income screen. The redesigned survey
records day laborers and other workers under raw codes 7 and 8, respectively,
so eligibility is applied after harmonization. There are 5,426,314 complete
records. Removing 142 fixed-effect singletons leaves 5,426,172 observations
in each pooled status model. The manuscript no longer
includes a separate salaried-workers analysis. Its earlier scripts and outputs
remain in the repository for historical comparison, not as current paper results.

Primary monthly income sums P6500, P6590S1, P6600S1, and P6750, with sentinel
values 98 and 99 treated as missing. A row with all components missing remains
missing. P7070, the second-job component, is excluded. No new income imputation
is performed. Hourly income uses usual main-job hours, and the annual price
factors in `primary_income_output/price_factors.json` retain the paper's
end-of-year CPI conversion to 2025 pesos.

The weights are DANE's retrospective CNPV 2018 population factors in 2008-2009,
official frame-bridge/empalme factors in 2010-2019, and native marco 2018 factors
in 2021-2025. The empalme factors must not be replaced by bare retrospective
population factors. DANE's adjustment also addresses the change in sampling
frame. Monthly weights divided by 12 give annual-average worker counts.

Original person keys are used to join income, characteristics, and weights.
Cabecera and resto modules are mutually exclusive. Area modules are not added
again to cabecera. All merges require unique person-month keys and complete
matches. Codes for status in employment are aligned across questionnaires.
The Stata data label identifies already-aligned codes so that
`harmonize_occupation.R` does not recode them a second time.

## Status-Specific Models

The pooled specifications use the same complete sample.

- M0: size-by-formality coefficients with level controls for status in employment.
- `M1_no_formality` estimates status-by-size intercepts and omits pension contribution status.
- M1: status-by-size intercepts and status-specific formal level differences.
- M2: intercepts for every observed status-by-size-by-formality cell.

All retain common sex, age, age-squared, and education coefficients and
sector-department-year fixed effects. M0 and M1 are not nested. M2 nests both.
The primary cluster is sector-department. Pooled contrasts are also reported
with sector clustering. Dynamic endpoint tests additionally report department
and two-way clustering. The documented fixest eigenvalue correction is used
when a clustered covariance is not positive semidefinite.

From the repository root, after building the current Stata input and the M0
outputs with the pipeline below:

```sh
Rscript replication/status_interactions.R
Rscript replication/status_extensions.R
python replication/build_status_tables.py
Rscript replication/plot_status_results.R
Rscript replication/plot_status_coefficients.R
Rscript replication/plot_employment_size_heatmap.R
python replication/validate_status_results.py
```

Both estimation scripts accept the input `.dta` path as their first argument.
The pooled R estimator accumulates the weighted least-squares equations
within sector-department-year cells and the score sums used for cluster
inference. `Rscript replication/status_interactions.R --dense` fits the
same individual-level equations with `fixest::feols` on machines with enough
memory for the full indicator matrix. Annual and joint M2 endpoint fits use
`feols`. The common size-by-year benchmark likewise computes its sparse
year-specific columns in blocks and checks its full covariance against a
two-year `feols` fit.
The full `run_primary_revision.py` runner executes these steps after the older scenarios so that
legacy M0 scenario generators cannot overwrite the published M2 tables.
It does not run the historical salaried-worker scripts.

### Time interactions

The time-by-size regression extends the fully controlled common-gradient
model. Only the eight size coefficients vary by survey year or, in a second
fit, by 2008–2019 versus 2021–2025. The year-by-status-by-size regression
interacts each observed combination of status in employment and firm size with
year and omits pension contribution status. The four-way regression also
interacts those cells with formality. In both models with gradients by status in employment,
the worker slopes vary by year. All three regressions use economic
activity–region–year fixed effects, GEIH expansion weights, and 101+ as the
within-period reference.

Run the following commands from the reconstructed person records.

~~~sh
OPENBLAS_NUM_THREADS=1 python replication/time_interactions.py
Rscript replication/validate_time_interactions.R
python replication/build_time_tables.py
Rscript replication/plot_time_interactions.R
~~~

The aggregate files in `time_output/` contain annual common gaps, the 2025
contrasts by status in employment, two-period estimates and tests, and sample and
cluster counts. `status_size_2025.csv` covers all 56 comparisons pooling
pension contributors and noncontributors. Each row includes unweighted counts
and distinct activity–region counts for the size and its 101+ reference.
Empty cells have blank estimates. The reporting flag implements the same
minimum of 30 observations and 10 clusters at each size used for
`four_way_2025.csv`. Cluster scores are summed across all years of each activity–region
cell. The one-way sandwich uses $G/(G-1)$ times $(N-1)/(N-K-1)$, where
all absorbed activity–region–year effects are nested within the clusters
and $K$ counts the model slopes. The joint fits retain cross-period
covariances. The 2025 block uses the full year-interacted model's correction
and 558 degrees of freedom. Percentage-gap limits transform log-scale
limits. In `period_changes.csv`, `low_pp` and `high_pp` are delta-method
limits for the difference in percentage points. `ci_low` and `ci_high`
are limits for the percentage change in the earnings ratio.

The R check recovers the two-period common regression and the endpoint
coefficients of the annual common regression from the full Stata microdata,
including their clustered standard errors and joint tests. A second
fixed-effects parameterization independently verifies
the private-employee 51–100 contrasts, their clustered standard errors, and
the difference in changes by formality. The estimator also checks 2025
contrasts and standard errors against the annual R outputs after accounting
for the different finite-sample corrections. For the model without formality,
the R check independently recovers all 2025 log gaps, cluster standard errors,
confidence limits and support flags using the year blocks from the Stata
microdata and their combined rank for the joint correction.

### Results by status in employment

The heatmap can also be rebuilt directly from `status_output/cells_by_year.csv`.
Its 2025 row percentages divide each cell's expanded worker count by the total
for its status in employment and formality. Rows with zero total weight are omitted.

Current pooled coefficients, covariance matrices, contrasts, cell counts, M2
annual and joint-endpoint estimates, income aggregates, and validation results
are in `status_output/`. The joint-endpoint covariance CSV is gzip-compressed
to keep GitHub/Overleaf synchronization lightweight. The validator reads it
directly. Labels containing `preferred` elsewhere in the source
are legacy identifiers. `preferred_output/` and `output/` retain M0 benchmarks,
not M2 results. The literature elasticity and quadratic checks remain explicitly
M0-based comparisons. They are not interpreted as M2 coefficients.

The archived M0 diagnostic `output/best_destination_uncertainty.csv` draws
20,000 profiles from the fitted covariance matrix. Changing the reference
changes the simulated draws even with the same seed. The aggregate validation
checks the M0 scenario gains and their analytical confidence bounds directly.

M2 annual regressions allow all cell intercepts and worker slopes to change by
year. Joint 2008/2025 estimation preserves cross-year cluster covariance and is
checked against the two separate annual fits. Annual 2020 data are not used.
Sparse or absent cells do not produce artificial zero contrasts. The main
reported size contrasts compare workers with the same status in employment
across firm sizes, using 101+ as the reference. M2 makes this comparison separately for formal and
informal workers. Government and employer solo records contribute to estimation and are
flagged in the reporting code. An occupied 101+ cell is required to estimate a
within-group gap. The pooled tables require at least 30 observations
and ten sector-department clusters at both sizes. The main-text coefficient figure
plots the eight size contrasts from `M1_no_formality` for each category of status in employment.
The two appendix figures show the M2 estimates for formal and informal workers.
All three flag small cells and solo government employees or employers.
Vertical scales vary by status in employment. The two M2 panels for the
same category share a scale. The 101+ reference is fixed at zero in each panel.
Each panel title reports the unweighted number of observations across all nine
firm sizes for the workers included in that panel. The figures
use `status_output/contrasts.csv` for estimates and `status_output/cells_pooled.csv`
for counts.
Dynamic figures compare
11–19 with 101+ for private employees and solo with 101+ for own-account workers.
The percentages are `100 * expm1(log_income_at_size - log_income_at_101_plus)`.
Confidence intervals use the covariance of the two estimated log incomes.

Income scenarios apply pooled M2 coefficients to the 2025 sample. In
`all_to_101_same_formality`, every worker is assigned to the 101+ category
with their original formality and status in employment. The main
scenario table and the appendix baseline comparison also report the identical
joint assignment to formal 101+ employment under M0. The table builder reads
the weekly `combined_formal_101`, `unrestricted` results from
[`output/scenario_results.csv`](output/scenario_results.csv) for M0 and
[`status_output/income_scenarios.csv`](status_output/income_scenarios.csv)
for M2. Each model supplies its own predicted baseline. The observed-baseline
calculation applies each model's earnings ratios to the same observed weekly
earnings for every worker.

Worker characteristics, hours, weights, and absorbed effects stay fixed. The
small-firm assignment moves workers with occupation code 4 and formality 0
(informal own-account) at any original size to occupation code 1, size code
2, and formality 1 (formal private salaried employment in a firm with 2–3
workers). The main assignment uses `unrestricted` and moves every initially
informal own-account worker. The local check, `both_present_2025`, reassigns
a worker only if at least one respondent in the same sector and department
held the destination job in 2025. The origin is observed for every candidate
by construction. All population and income totals use expansion weights.
All actual 2025 destinations exist in the pooled status-size-formality grid.
More detailed sector-department destination cells need not exist. Support
screens leave workers at origin and keep the all-worker denominator unchanged.
Predicted weekly income is hours times exponentiated fitted log hourly income.
A common retransformation factor cancels from percentage changes.

[The small-firm results](status_output/informal_own_to_formal_private_2_3.csv)
give full-period M2 changes for all 2025 workers and for all initially informal
own-account workers. Each denominator includes workers kept at their
original job in the local check. The `mover_gain_pct` column uses only reassigned workers' baseline
income. [Income scenarios](status_output/income_scenarios.csv)

The support diagnostics record the rule for each assignment in `reported_support`.
The breakdown by status in employment follows that rule. The replication
files retain the alternative counts for sensitivity checks.
Two-sided rules count both the original occupation-size-formality cell and
the assigned destination cell in the same sector and department. Confidence
intervals use the full sector-department clustered covariance and condition on
baseline income, hours, survey weights and assignments.

The appendix also compares private-sector employees with own-account workers
at fixed size and formality. The [cell estimates](status_output/own_account_private_cells.csv)
include confidence intervals and 2025 survey counts. The [fixed-size,
fixed-formality comparison](status_output/own_account_private_scenarios.csv)
retains the results by original formality group.

The extension script reconstructs fitted values using the pooled coefficients
and weighted residual means within fixed-effect cells. Its weighted RMSE must
match the original pooled M2 fit. It independently checks individual and
origin-destination aggregation. The Python validator reconstructs 368 estimable pooled
contrasts, endpoint tests and unrestricted assignments from the exported
coefficients, covariances, and national income aggregates. It checks the
published assignments against the totals by status in employment. These checks
use the exported estimates. The earlier local Stata input had MD5
`9c8532a90e3ec255de1ff3b9b292ed0d`. The 101+ revision rebuilt the input
from DANE. Its hash and the validation against published monthly counts and
weights are in `status_output/reference_101_sample_check.json`. Stata file
headers include the creation time.

The extensions use R 4.5.2 and fixest 0.14.1. Ignored local caches under
`build/status_extensions/` include input MD5, formula, observation count, and
fixest version in their keys. `status_interactions.R` always re-estimates its
pooled models. Its aggregate `.rds` file is reproducible but ignored by Git.
Detailed fixed-effect support counts and individual-level files are not published.

## Software Environment

Use a separate Python virtual environment. The tested environment used Python
3.12.14. [requirements-tested.txt](requirements-tested.txt) pins the observed
versions of numpy, pandas, scipy, and Pillow used by the numerical pipeline,
validators, and image checks. It records direct dependencies, not a complete
transitive lock file. From the repository root on Windows:

```powershell
py -3.12 -m venv .venv
& '.venv/Scripts/python.exe' -m pip install -r replication/requirements-tested.txt openpyxl==3.1.5
& '.venv/Scripts/Activate.ps1'
```

The `python` commands below refer to this environment. Without activation,
invoke `.venv/Scripts/python.exe` explicitly. The local, untracked
`build/qa_dependencies/` directory is not a replication requirement. The pins
match the installed libraries used for validation, but installation into a new
virtual environment has not been tested in this audit.
The official CPI workbook validator additionally requires openpyxl. The command
above pins its observed installed version, 3.1.5.

R requires haven, dplyr, fixest, ggplot2, scales, tidyr, readr, and stringr.
Install them in a standard R library or supply an absolute library directory
through `R_LIBS_USER`. The sensitivity outputs record its tested R and package
versions separately.

## Public Microdata

Obtain the original archives from DANE's
[GEIH catalog](https://microdatos.dane.gov.co/).
The relevant source families are:

- 2008 and 2009 monthly SAV archives, plus each year's CNPV 2018 weight supplement.
- Official GEIH empalme annual ZIPs for 2010-2019.
- The two marco 2018 semester ZIPs for 2021.
- Monthly GEIH ZIPs for 2022-2025.

The complete inventory of the 86 archives used in the all-year reconstruction
is [raw_source_manifest.json](primary_income_output/raw_source_manifest.json).
It records each filename, DANE source URL, file size, and SHA256 hash. The legacy
`downloaded_source_manifest.json` covers only 69 of these 86 sources and is not
the complete inventory.

Place them in a local directory and set `GEIH_RAW_DIR` to that directory.
Expected filenames are `SAV_GEIH_YEAR_MM.zip`, `GEIH_Empalme_YEAR.zip`,
`GEIH_2021_marco2018_I.zip`, `GEIH_2021_marco2018_II.zip`,
`GEIH_YEAR_MM.zip`, and `Fex proyecciones CNPV 2018_YEAR.zip`.
The 2008 and 2009 SAV conversion avoids income fields absent from some of the
parallel CSV releases. Source validation summaries and coverage counts are in
`primary_income_output/`. Individual observations are never committed.

From this repository, run:

```text
python replication/prepare_historical_sav.py 2008 2009
Rscript --vanilla replication/convert_historical_sav.R .. 2008 2009
python replication/reconstruct_primary_income.py
python replication/build_primary_input.py data/primary_records
```

The historical converter's first argument is the parent directory, used only
to locate an optional local R package library. Standard installed R packages
also work. Use the software environment described above for reconstruction,
estimation, and numerical validation.

The resulting `data/GEIH_primary_income_2008_2025.dta` is the default input
to the current estimators. Raw archives, annual records, and the Stata file are
excluded from Git and must not be synced through Overleaf.

## Estimation and Rendering

```text
python replication/run_primary_revision.py --rscript /path/to/Rscript
python replication/run_primary_revision.py --suite worker-profiles --rscript /path/to/Rscript
```

The runner refreshes common-premium specifications, controls for geography and status in employment, size-by-formality interactions, historical contrasts for validation,
annual and joint-endpoint models, M1 and M2, elasticities, quadratics,
income scenarios, conventional clustering comparisons, and manuscript figures
and tables. Benchmark plots that the historical slide deck also uses have
separate `_101_en.png` and `_101_es.png` files for the revised manuscript.
Descriptives are staged in `build/descriptive_refresh/` before their numerical
rows are transferred to the edited manuscript tables, preserving captions,
notes, and grouping.

The minimum-wage ridgelines use weighted Gaussian kernel densities of the
log2 hourly-income ratio, with a common bandwidth of 0.12. Each curve is
rescaled to the same peak height. The curves show distributional shape, not
relative population mass. Separate share labels report each size category's
weight within its formality group.

The separate `worker-profiles` suite takes the complete 2025 annual records,
the primary Stata input, and the 12 monthly DANE archives in `GEIH_RAW_DIR`.
It links detailed economic activity to individual workers, checks the expansion
weights and harmonized employment codes, and reproduces the education,
activity, and earnings profiles of formal solo workers and own-account workers
in 101+ firms. The tables in `formal_solo_output/` and `own_account_output/`
use the descriptive sample before removal of fixed-effect singletons. The
individual activity crosswalk stays in the Git-excluded `data/activity_audit/`
directory.

The sequential common-gradient regressions and the common-gradient regressions
with geographic controls use the same activity–region clustering across years.
Their unadjusted columns use the same 561 clusters and give identical
coefficients, standard errors and confidence intervals. Absorbing
activity–region–year effects leaves 559 clusters after singleton removal.
All contrasts use the full coefficient covariance matrix and two-sided tests.
Annual models allow all slopes to vary by year. Endpoint tests use joint
fully interacted 2008/2025 fits. Coefficients and samples stay fixed across
clustering conventions. Quadratics stop at degree two.

The published income calculations use pooled M2 coefficients and the weighted
2025 analysis sample. Historical salaried-worker calculations remain in their archived
outputs but are not refreshed or included in the paper. Workers already at the destination retain
their baseline predictions. All-worker totals and reassigned-worker means have
different denominators. The common retransformation factor cancels from ratios.

Wild-bootstrap files are historical and omitted from the manuscript. They have
not been recalculated for this sample. The current runner refreshes conventional
inference only. Do not combine the old bootstrap results with current estimates.

## Validation

### Firms with 101–200 and 201 or more workers in 2021–2025

The redesigned questionnaire records 101–200 workers as P3069 code 9 and
201 or more as code 10. Both responses occur in each of the 60 months. The
full-period regressions continue to pool the two responses. The extension
first estimates M0, M1 and M2 for 2021–2025 using that pooled category as the
reference. The second set of models uses ten categories and 201+ as the
reference on the same 1,679,365 observations. M2 compares workers within
status in employment and formality. The source questionnaire and field
instructions are available from DANE. [Questionnaire](https://microdatos.dane.gov.co/index.php/catalog/853/download/24257#page=58)
and [2025 field manual, p. 115](https://microdatos.dane.gov.co/index.php/catalog/886/download/24400#page=116).

Set GEIH_RAW_DIR to the directory with the 50 DANE archives for 2021–2025
listed in [the source manifest](primary_income_output/raw_source_manifest.json).
If the complete annual records have not yet been built, run the first command
below. The second runs the upper-size exercise from source records through
the manuscript figure and tables.

~~~sh
python replication/reconstruct_primary_income.py --years 2021 2022 2023 2024 2025
python replication/run_primary_revision.py --suite upper-tail --rscript Rscript
~~~

Use the runner's --records argument for complete annual CSVs in another
directory. The builder verifies the archive hashes, joins the original
P3069 response by year, month, household and person keys, and reconciles each
respondent's expansion weight and collapsed size with the primary sample.
There are 1,679,422 eligible records and 57 sector-department-year singleton
observations. Monthly counts and totals using FEX_C18 divided by 12 are in
[sample_monthly.csv](upper_tail_output/sample_monthly.csv).
[sample_size_cells.csv](upper_tail_output/sample_size_cells.csv) gives
unweighted counts and weighted employment for the estimation sample.

Outputs are in the [upper-tail replication directory](upper_tail_output).
The pooled M2 figure requires 30 observations and 10 sector-department
clusters at both sizes. Annual models fit each year separately. The endpoint
tests fit 2021 and 2025 jointly and retain the cross-year covariance under
four clustering procedures. The split specification uses 150.5 workers for
101–200 and 250 for 201+ in the continuous-size benchmarks, with alternatives
of 201 and 300 for the open category. The categorical regressions use only
the reported ranges.

The income scenarios use the 2025 population and the pooled coefficients
from each classification. The size-only assignment moves both formal and informal
workers to the top size while preserving their formality. Its all-worker gain
equals the sum of the two separate moves. Its interval uses the full M2 cell
covariance for the joint assignment. In both classifications the small-firm
scenario assigns all informal own-account workers to formal private
salaried jobs in the 2–3 category. Each panel also reports the
`both_present_2025` check on the same local destinations as the full-period
model, under both income baselines. Workers whose destination fails a support rule
keep their baseline earnings and stay in the all-worker denominator.
The population, hours and weights are common to both classifications.
Each model supplies its own baseline fitted income. The observed-income
sensitivity uses the same baseline earnings in both. The independent
microdata calculation checks the pooled and annual coefficients, support,
uncertainty and endpoint changes. It also verifies the collapsed annual
results against the original manuscript. See the
[independent checks](upper_tail_output/independent_validation.json) and
[scenario checks](upper_tail_output/scenario_validation.json).

To rebuild the new tables and figure from the aggregate results only:

~~~sh
python replication/run_primary_revision.py --suite upper-tail --start build_upper_tail_benchmarks.py --rscript Rscript
~~~

### Checking the seven-category sample and the 101+ results

The 86 DANE archives are listed in `primary_income_output/raw_source_manifest.json`.
To compare the 204 monthly counts and expansion-weight totals in the rebuilt
input with the published coverage, run from the repository root:

```sh
python replication/validate_reconstruction.py --records data/primary_records --rebuilt data/GEIH_primary_income_2008_2025.dta --published-coverage replication/primary_income_output/monthly_coverage.csv --source-dir "$GEIH_RAW_DIR" --output build/reference_sample_check
```

The first check fits the weighted regressions from individual annual records
after projecting out the fixed effects. The next two compare the production
and independent estimates with the current manuscript tables. They also
compare the annual estimates for 2010–2025 with the earlier 101+ results.
The two records removed from the earlier complete sample are unpaid family
workers observed in December 2008 and March 2009, so pooled and 2008 endpoint
estimates can differ across versions.

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python replication/verify_101_microdata.py --out build/verify_101_microdata --compare replication/status_output
python replication/validate_101_published.py --results replication --json replication/status_output/published_101_validation.json
python replication/validate_101_published.py --scope direct --results build/verify_101_microdata --json replication/status_output/direct_101_published_check.json
```

To reproduce the original change of reference on its historical sample of
5,426,316 complete records, use the 101+ aggregates at commit `0eede01` and
a full clone with the earlier published tables at `8e279a1`:

```sh
python replication/validate_101_published.py --historical --results /path/to/archived-101-checkout/replication --publication-repository /path/to/full-clone
```

### Comparing two local Stata inputs

For a fresh reconstruction, use a separate checkout and output directory. After
rebuilding all annual records and the Stata input, run the following command
with the five paths replaced by the actual locations:

```text
python replication/validate_reconstruction.py --records /path/to/clean/data/primary_records --rebuilt /path/to/clean/data/GEIH_primary_income_2008_2025.dta --baseline /path/to/adopted/data/GEIH_primary_income_2008_2025.dta --source-dir /path/to/assembled/raw --output /path/to/clean/build/reconstruction_validation
```

With `--baseline` the validator compares every rebuilt record
and column with the reference Stata input in chunks. If that input predates
the seven-category restriction, it applies the same rule to its harmonized
codes before comparing. It also checks the fresh annual
coverage and attrition for all 17 years and 204 months, and hashes the source
ZIPs. Checking the 2008–2009 SAV sources requires `Rscript` on the path and
the R package `haven`. In a shallow clone without `0eede01`, pass the earlier
monthly coverage CSV with `--upstream-coverage`. Its output is separate from
the reference data. A successful estimator
run from processed data does not establish successful reconstruction from raw
archives. To compare the coverage of the seven-category reconstruction with
the last sample that admitted both unpaid categories, run
`python replication/validate_primary_revision.py`. It writes
`build/primary_revision_comparison/primary_revision_checks.csv`. The original
pre-adoption audit can be supplied as an optional positional argument. The
current monthly coverage in `primary_income_output/` comes from the
seven-category sample.

The earlier independent rebuild from local copies of the 86 DANE archives
reproduced all 5,426,316 records and all columns of the earlier input at
`rtol=1e-12` and `atol=1e-10`, covering all 204 months. This validates
reconstruction from the local archive copies. The 101+ revision separately
downloaded the 86 archives and checked their hashes against the same manifest.

The reconstruction also writes `income_selection_YEAR.csv` with positive,
all-missing, and nonpositive main-job income counts among employed respondents
aged 15–120 in the seven eligible categories. These unweighted counts are
calculated before the remaining sample restrictions and are grouped by
salaried status, formality, and firm size. They underpin the data-section
footnote on missing and nonpositive income.

Validate the annual price factors against the downloaded DANE national CPI
workbook with:

```text
python replication/validate_price_factors.py /path/to/anex-IPC-Indices-sep2026.xlsx --source-url https://www.dane.gov.co/files/operaciones/IPC/sep2026/anex-IPC-Indices-sep2026.xlsx --output /path/to/cpi_validation
```

The workbook path, source URL, and output directory are required. The check uses
December index levels and compares each adopted factor with the 2025 index
divided by that year's index. The retained `integral_audit_output/cpi_validation.csv`
and `cpi_source.json` record all 17 levels and factors, the source URL, and the
workbook SHA256. Their maximum absolute factor difference is below `1e-12`.

After the clean estimation pipeline finishes, compare only its newly generated
CSV outputs with the retained reference checkout:

```text
python replication/validate_output_replication.py --replica /path/to/clean --reference /path/to/adopted --output /path/to/clean/build/output_validation --since-epoch RECORDED_UTC_START_EPOCH
```

All four arguments are required. Record the clean run's UTC Unix start time
before launching it and pass that value to `--since-epoch`. The validator uses
`rtol=1e-9` and `atol=1e-7`, listing older or copied CSVs as not tested. It does
not establish that those older assets were regenerated, and it does not compare
model-cache or PDF bytes.

`regression_output/previous_table_comparison.csv` compares newly estimated
coefficients and standard errors with the manuscript tables present before
the table updater runs. It is a run-relative diagnostic, not a comparison
between independent estimation runs. The original primary-income adoption
differences are preserved in
`regression_output/historical_primary_adoption_table_comparison.csv` and are
excluded from current replication evidence. The current diagnostic records
agreement with the adopted tables up to floating-point precision.

For the adopted estimation outputs, run:

```text
python replication/validate_regression_outputs.py
python replication/validate_regression_tables.py
python replication/validate_preferred_extensions.py
python replication/validate_descriptive_status.py
python replication/validate_status_results.py
python replication/validate_quadratic_preferred.py
python replication/inference_audit_validate.py
```

These checks independently reconstruct contrasts, covariance-based standard
errors, p-values, confidence intervals, and income ratios from aggregate
outputs. They check reference invariance, sample counts, table values, equation
references, and consistency of the two abstracts. The separate approved
pre-adoption audit provides another comparison against the integrated pipeline.
The descriptive-status check uses the individual annual records to verify
the 17 annual populations, the earnings comparisons by status in employment
and formality, and the hourly and monthly minimum-wage comparisons.
To redraw the four-panel figure for private-sector employees and own-account
workers from the published cell means and employment shares, run
`Rscript replication/plot_status_formality_income.R`.

Compile `main.tex` for the author version and
`manuscript_no_author_details.tex` for the anonymous version. Both use the same
section and figure files. The title page remains separate.

## Archived 2010-2025 Period Sensitivity

This exploratory check is retained for the audit record but is excluded from
the manuscript and presentation at the author's request. The main comparison
remains 2008-2025. Its scripts and outputs are not part of the main replication
sequence.

This separate exercise drops 2008-2009 while retaining 2010-2019 and 2021-2025.
It uses the adopted processed input, not a new reconstruction of the raw
archives. It does not replace the 2008-based manuscript results. Income, prices,
hours, occupation codes, formality, firm-size categories, and weights are
unchanged. In particular, monthly weights remain divided by 12.
Both complete observations excluded by the seven-category rule fall in
2008–2009. The retained-person counts and hashes for each later year are
recorded in [retained_records.csv](period_sensitivity_output/retained_records.csv).

Run from this repository with R packages installed in a standard library or an
absolute directory supplied through `R_LIBS_USER`. For the existing Windows
workspace library:

```powershell
$env:R_LIBS_USER = (Resolve-Path '../CJC-Monitor/.Rlib').Path
& 'C:/Program Files/R/R-4.5.2/bin/Rscript.exe' --vanilla replication/period_sensitivity.R
python replication/validate_period_sensitivity.py
python replication/build_period_sensitivity_table.py
```

The final command renders the retained, unreferenced
`Paper/sections/period_sensitivity_table.tex` from the validated endpoint
outputs. Neither document includes this table. The command does not estimate
additional models or replace the 2008-based results.

Use the Python environment described above for validation and table rendering.
The R script requires haven, dplyr, and fixest. It fixes estimation and numerical
thread settings at two. An optional first positional argument supplies another
path to the identical adopted Stata file, whose MD5 must match the baseline
provenance. It does not read baseline model caches. The baseline aggregate CSVs
remain read-only references for sample checks and comparisons.

The script estimates exactly four models: a pooled preferred model and a joint,
fully interacted 2010/2025 model for each of the full and salaried samples.
Both retain Solo as the reference, the preferred controls and fixed effects,
and sector-department clustering. Sector-clustered inference uses the same
fits. There are 4,839,346 complete full-sample records and 2,476,870 complete
salaried records. Separate singleton exclusions leave 4,839,217 and 2,476,733
estimation observations. Joint endpoints use 653,437 and 335,655 observations.

Annual profiles for retained years are reused because those regressions are
estimated separately by year. Their sample counts and joint-endpoint point
estimates are checked against the adopted annual outputs. The new endpoint
standard errors come from the joint fits, preserving cross-year covariance.
Changes over 2010-2025 and 2008-2025 cover different intervals and are not
tests of the same endpoint contrast.

The four existing 2025 scenarios use each sample's newly fitted pooled
coefficients and fixed effects, retaining its original 2025 workers, hours,
and weights. Outputs distinguish all-worker totals, reassigned-worker means,
and target-group totals. The separate `Salaried_full_coefficients` rows apply
the new full-sample predictions to salaried workers as a composition comparison.
Only unrestricted, predicted weekly-income scenarios are recalculated here.
The common retransformation factor cancels from all reported gains. This
exercise adds no bootstrap, model families, or scenario confidence intervals.

Aggregate outputs are written only to `replication/period_sensitivity_output/`.
Private fitted-value caches and local environment details are written only to
`build/period_sensitivity/`, which is excluded from Git. Cache keys include the
input hash, retained years, script and occupation-harmonization hashes, model,
formula, sample count, and R/package versions. Removing only this exercise's
four model RDS files forces its four fits to run again.

`validate_period_sensitivity.py` reconstructs estimates, standard errors,
two-sided t tests, confidence intervals, and income ratios from the exported
coefficients, full covariance matrices, and origin-destination aggregates. It
also checks populations, monthly coverage, annual/joint consistency, unchanged
nonmovers, and baseline reference hashes. It writes `validation.json` and three
baseline-comparison CSVs only in the sensitivity output directory.
It also exports precise endpoint test statistics and the informal-minus-formal
101+/Solo log-premium contrasts in 2010, in 2025, and in their change, using
the existing joint covariance matrices without additional fits. These contrasts
compare size premiums, not formal-informal income levels. The local saved-fit
audit in `build/period_sensitivity/check_saved_fits.R`, when available, checks
the original 2010 fit coefficients, standard errors, and p-values and exports
independent R calculations. The Python validator cross-checks these audit
receipts when present. They are not required to run the four-fit sensitivity
on another machine.
`package_versions.csv` and `provenance.txt` record the actual R runtime and
loaded package versions, including package build versions. `validation.json`
records the Python and numerical-package versions. These receipts describe the
run actually performed and do not claim fresh raw-data replication.
