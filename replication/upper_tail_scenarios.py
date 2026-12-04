"""2025 weekly-income scenarios for the 2021–25 M2 fits, following status_extensions.R."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import t as student_t

from build_primary_input import ANALYSIS_STATUS_CODES, EDUCATION

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "replication/upper_tail_output"
KEY = ["anio", "MES", "DIRECTORIO", "SECUENCIA_P", "ORDEN"]
LOCATION = ["sector_hom_cod", "depto"]
CELL = ["occupation", "size", "formal"]
LOCAL = LOCATION + CELL
DESIGNS = {"collapsed": (9, "101+"), "detailed": (10, "201+")}
SMALL_FIRM = "informal_own_to_formal_private_2_3"
LOCAL_CHECK = "both_present_2025"
SCENARIOS = ("formalize_same_size", "formal_to_top", "informal_to_top", "all_to_top_same_formality",
             "combined_formal_top", "own_account_to_private", SMALL_FIRM)
MODEL_TERMS = r"osf::o(\d+)_g(\d{2})_f([01])"


def read_sample(path):
    """Count local destinations in the pooled estimation sample and retain 2025 people."""
    rename = {"posicion_ocupacional": "occupation", "tamano_hom_cod": "size"}
    fields = KEY + LOCATION + list(rename) + [
        "formal", "fex", "horas", "log_ingreso_hora_real", "mujer", "edad", "educ_hom_cod"]
    counts, people = [], []
    with pd.read_stata(path, columns=fields, convert_categoricals=False, chunksize=50_000) as chunks:
        for chunk in chunks:
            chunk = chunk.rename(columns=rename)
            chunk = chunk.loc[chunk.occupation.isin(ANALYSIS_STATUS_CODES)]
            if chunk.isna().any().any() or not chunk["anio"].between(2021, 2025).all():
                raise ValueError("Incomplete records or dates outside the 2021–25 estimation window")
            counts.append(chunk.groupby(["anio"] + LOCAL, sort=False).size())
            people.append(chunk.loc[chunk.anio.eq(2025)])
    cells = pd.concat(counts).groupby(level=["anio"] + LOCAL).sum().rename("n").reset_index()
    fe_n = cells.groupby(["anio"] + LOCATION)["n"].transform("sum")
    singleton_n = int(cells.loc[fe_n.eq(1), "n"].sum())
    cells = cells.loc[fe_n.gt(1)].copy()
    retained = cells.loc[cells.anio.eq(2025), LOCATION].drop_duplicates()
    people = pd.concat(people, ignore_index=True).merge(retained, on=LOCATION, validate="many_to_one")
    if people.duplicated(KEY).any() or not (people[["fex", "horas"]] > 0).all().all():
        raise ValueError("Invalid worker keys, expansion factors or hours")
    if not cells["size"].isin(range(1, 11)).all() or not cells.formal.isin([0, 1]).all():
        raise ValueError("Unexpected size or pension-contribution category")
    recorded = cells.loc[cells.anio.eq(2025)].set_index(LOCAL)["n"].sort_index()
    pd.testing.assert_series_equal(people.groupby(LOCAL).size(), recorded, check_names=False)
    return people, cells, singleton_n


def add_predictions(people, path):
    etas = ["eta_" + k for k in DESIGNS]
    fitted = pd.read_csv(path, usecols=KEY + etas)
    target = people.merge(fitted, on=KEY, how="outer", validate="one_to_one", indicator=True)
    if not target.pop("_merge").eq("both").all() or not np.isfinite(target[etas]).all().all():
        raise ValueError("2025 estimation rows and the two sets of fitted values do not match")
    return target


def scenario_destination(origin, scenario, top):
    destination = origin[LOCAL].copy()
    if scenario == "formalize_same_size":
        destination["formal"] = 1
    elif scenario == "formal_to_top":
        destination.loc[origin.formal.eq(1), "size"] = top
    elif scenario == "informal_to_top":
        destination.loc[origin.formal.eq(0), "size"] = top
    elif scenario == "all_to_top_same_formality":
        destination["size"] = top
    elif scenario == "combined_formal_top":
        destination["size"] = top
        destination["formal"] = 1
    elif scenario == "own_account_to_private":
        destination.loc[origin.occupation.eq(4), "occupation"] = 1
    elif scenario == SMALL_FIRM:
        eligible = origin.occupation.eq(4) & origin.formal.eq(0)
        destination.loc[eligible, ["occupation", "size", "formal"]] = [1, 2, 1]
    else:
        raise ValueError(f"Unknown scenario {scenario}")
    return destination


def destination_counts(cells, top):
    pooled = cells.assign(size=cells["size"].clip(upper=top))
    return pooled.groupby(LOCAL)["n"].sum()


def cell_coefficients(coefficients, top):
    """Only the explicitly normalized, observed reference cell has an assigned zero."""
    slopes = coefficients.loc[coefficients.term.str.startswith("osf::"), ["term", "coefficient"]]
    terms = slopes.term.str.extract(MODEL_TERMS)
    if terms.isna().any().any() or slopes.term.duplicated().any():
        raise ValueError("Unrecognized or duplicate M2 cell terms")
    ref_term = f"osf::o1_g{top:02d}_f1"
    if ref_term in slopes.term.values:
        raise ValueError("The declared reference cell has an estimated coefficient")
    terms.columns = CELL
    terms = terms.astype(int)
    terms["coefficient"] = slopes.coefficient
    reference = pd.DataFrame([[1, top, 1, 0.0]], columns=CELL + ["coefficient"])
    values = pd.concat([terms, reference]).set_index(CELL)["coefficient"]
    if values.index.duplicated().any() or not np.isfinite(values).all():
        raise ValueError("Invalid reported cell coefficients")
    return values, slopes.term.tolist()


def cell_covariance(covariances, cell_terms):
    selected = covariances.loc[covariances.term1.isin(cell_terms) & covariances.term2.isin(cell_terms)]
    matrix = selected.pivot(index="term1", columns="term2", values="covariance").loc[cell_terms, cell_terms]
    cov = np.pad(matrix.to_numpy(), (0, 1))
    if not np.isfinite(cov).all():
        raise ValueError("Incomplete covariance")
    np.testing.assert_allclose(cov, cov.T, rtol=1e-10, atol=1e-12)
    return cov


def reconstruct_2025_eta(people, coefficients, top):
    """Absorbed effects are year-specific. Recover the 2025 effects from the people in that year."""
    cell, _ = cell_coefficients(coefficients, top)
    origin = people[CELL].assign(size=people["size"].clip(upper=top))
    linear = cell.reindex(pd.MultiIndex.from_frame(origin)).to_numpy(copy=True)
    b = coefficients.set_index("term").coefficient
    age = people.edad.to_numpy(dtype=float)
    linear += b["mujer"] * people.mujer.to_numpy() + b["edad"] * age + b["edad2"] * age**2
    education = people.educ_hom_cod.map(EDUCATION)
    if education.isna().any():
        raise ValueError("Unknown education code")
    for term in b.index[b.index.str.startswith("educacion::")]:
        linear += b[term] * education.eq(term.removeprefix("educacion::")).to_numpy()
    group, _ = pd.MultiIndex.from_frame(people[LOCATION]).factorize()
    weights = people.fex.to_numpy()
    residual = people.log_ingreso_hora_real.to_numpy() - linear
    effect = np.bincount(group, weights=weights*residual) / np.bincount(group, weights=weights)
    eta = linear + effect[group]
    if not np.isfinite(eta).all():
        raise ValueError("Missing reconstructed fitted income")
    return eta


def target_strata(people, design, top):
    """Sum both weekly-income baselines in the exact cells on which eligibility varies."""
    target = people.assign(size=people["size"].clip(upper=top))
    target["weight_sq"] = target.fex ** 2
    target["predicted"] = np.exp(target["eta_" + design]) * target.horas * target.fex
    target["observed"] = np.exp(target.log_ingreso_hora_real) * target.horas * target.fex
    grouped = target.groupby(LOCAL, sort=True)
    strata = grouped.agg(n=("fex", "size"), workers=("fex", "sum"), weight_sq=("weight_sq", "sum"),
                         predicted=("predicted", "sum"), observed=("observed", "sum"))
    strata["neff"] = strata.workers**2 / strata.weight_sq
    if (strata.neff > strata.n + 1e-9).any() or not np.isfinite(strata).all().all():
        raise ValueError("Invalid income mass or Kish effective sample size")
    return target, strata.reset_index(), grouped.ngroup().to_numpy()


def weighted_share(part, whole):
    return 100 * part / whole if whole > 0 else np.nan


def apply_support(origin, destination, wanted, allow_local):
    global_blocked = wanted & (destination < 0)
    local_blocked = wanted & (destination >= 0) & ~allow_local
    moved = wanted & (destination >= 0) & allow_local
    final = origin.copy()
    final[moved] = destination[moved]
    if not np.array_equal(wanted, moved | local_blocked | global_blocked):
        raise ValueError("Proposed reassignments do not reconcile")
    if not np.array_equal(final != origin, moved):
        raise ValueError("A blocked or ineligible worker changed cell")
    return final, moved, local_blocked


def income_summary(strata, moved, origin, final, b, cov, critical, method, person_mass, stratum_id):
    mass = strata[method].to_numpy()
    denominator = mass.sum()
    log_change = b[final] - b[origin]
    increment = mass * np.expm1(log_change)
    gain = weighted_share(increment.sum(), denominator)
    # Delta-method inference as in income_counterfactuals.R. Conditional on the two baselines,
    # assigned destinations, fixed hours and expansion factors, only the cell contrasts vary.
    change_mass = mass[moved] * np.exp(log_change[moved])
    gradient = (np.bincount(final[moved], weights=change_mass, minlength=len(b))
                - np.bincount(origin[moved], weights=change_mass, minlength=len(b))) * 100 / denominator
    # Perturb the cell coefficients directly, holding the normalization and baseline fixed.
    direction = np.cos(np.arange(len(b)))
    direction[-1] = 0
    step = 1e-5
    perturb = step * (direction[final] - direction[origin])
    forward = np.expm1(log_change + perturb)
    backward = np.expm1(log_change - perturb)
    numerical_gradient = 100 * np.sum(mass * (forward-backward)) / (2 * step * denominator)
    np.testing.assert_allclose(direction @ gradient, numerical_gradient, atol=1e-7, rtol=1e-9)
    variance = float(gradient @ cov @ gradient)
    if variance < -1e-10:
        raise ValueError("Negative variance for the aggregate scenario contrast")
    half_width = critical * np.sqrt(max(0.0, variance))
    # Independent person-level ratio of weekly totals, including all retained nonmovers.
    aggregate_cf = (person_mass * np.exp(b[final[stratum_id]] - b[origin[stratum_id]])).sum()
    direct_gain = 100 * (aggregate_cf / person_mass.sum() - 1)
    if abs(gain - direct_gain) > 1e-9:
        raise ValueError("Person-level and cell-aggregated income changes differ")
    return dict(gain_all_pct=gain, ci_low_pct=gain-half_width, ci_high_pct=gain+half_width,
                gain_movers_pct=weighted_share(increment.sum(), mass[moved].sum()),
                baseline_weekly_income=denominator, counterfactual_weekly_income=denominator + increment.sum(),
                aggregation_error_pp=gain-direct_gain), increment


def evaluate(design, top, label, people, cells, coefficients, covariances, critical, outputs,
             rules_to_check=None, scenarios=SCENARIOS):
    pooled_local = destination_counts(cells, top)
    national = pooled_local.groupby(level=CELL).sum()
    values, terms = cell_coefficients(coefficients, top)
    cov = cell_covariance(covariances, terms)
    b = values.to_numpy()
    target, strata, stratum_id = target_strata(people, design, top)
    workers = strata.workers.to_numpy()
    total_workers = workers.sum()
    n = strata.n.to_numpy()
    local_2025 = strata.set_index(LOCAL)
    national_2025 = local_2025.n.groupby(level=CELL).sum()
    origin = values.index.get_indexer(pd.MultiIndex.from_frame(strata[CELL]))
    if (origin < 0).any():
        raise ValueError("An observed 2025 origin has no identified M2 cell coefficient")
    for scenario in scenarios:
        destination = scenario_destination(strata, scenario, top)
        index = pd.MultiIndex.from_frame(destination[CELL])
        local_index = pd.MultiIndex.from_frame(destination[LOCAL])
        wanted = strata[CELL].ne(destination[CELL]).any(axis=1).to_numpy()
        intended_workers = workers[wanted].sum()
        dest = values.index.get_indexer(index)
        globally_blocked = wanted & (dest < 0)
        global_n = national.reindex(index, fill_value=0).to_numpy()
        pooled_n = pooled_local.reindex(local_index, fill_value=0).to_numpy()
        now = local_2025[["n", "neff"]].reindex(local_index, fill_value=0)
        now_n, now_neff = now.n.to_numpy(), now.neff.to_numpy()
        if (now_n > pooled_n).any() or (pooled_n > global_n).any():
            raise ValueError("Destination counts do not nest across geography or time")
        key = dict(classification=design, top_size=label, scenario=scenario)
        diagnostic = dict(key, intended_n=int(n[wanted].sum()), intended_workers=intended_workers,
                          global_unidentified_n=int(n[globally_blocked].sum()),
                          global_unidentified_workers=workers[globally_blocked].sum())
        for tag, mask in {"global_absent": global_n == 0, "global_unidentified": dest < 0,
                          "global_n_lt30": global_n < 30, "local_pooled_absent": pooled_n == 0,
                          "local_2025_absent": now_n == 0, "local_pooled_n_lt30": pooled_n < 30,
                          "local_2025_n_lt30": now_n < 30}.items():
            diagnostic[tag + "_pct_of_intended"] = weighted_share(workers[wanted & mask].sum(), intended_workers)
        outputs["support"].append(diagnostic)
        requested = destination.loc[wanted, CELL].assign(intended_n=n[wanted], intended_workers=workers[wanted])
        for k, row in requested.groupby(CELL).sum().iterrows():
            outputs["destination_support"].append(dict(key, **dict(zip(CELL, k)), n_pooled=national.get(k, 0),
                n_2025=national_2025.get(k, 0), estimable=k in values.index,
                intended_n=int(row.intended_n), intended_workers=row.intended_workers))
        rules = {"unrestricted": np.ones(len(strata), dtype=bool), "pooled_n30": pooled_n >= 30,
                 "target_n10": now_n >= 10, "target_n30": now_n >= 30, "target_n50": now_n >= 50,
                 "target_neff30": now_neff >= 30}
        if scenario == SMALL_FIRM:
            # Every origin is observed in 2025 by construction.
            rules[LOCAL_CHECK] = now_n > 0
        for rule, allow_local in rules.items():
            if rules_to_check is not None and rule not in rules_to_check:
                continue
            final, moved, local_blocked = apply_support(origin, dest, wanted, allow_local)
            movers = workers[moved].sum()
            state = dict(key, rule=rule, n=int(n.sum()), workers=total_workers,
                         intended_n=int(n[wanted].sum()), intended_workers=intended_workers,
                         effective_movers_n=int(n[moved].sum()), effective_movers=movers,
                         effective_movers_share_pct=weighted_share(movers, total_workers),
                         global_unidentified_n=int(n[globally_blocked].sum()),
                         global_unidentified_workers=workers[globally_blocked].sum(),
                         local_blocked_n=int(n[local_blocked].sum()), local_blocked_workers=workers[local_blocked].sum())
            for method in ("predicted", "observed"):
                summary, increment = income_summary(strata, moved, origin, final, b, cov, critical, method,
                                                    target[method].to_numpy(), stratum_id)
                outputs["results"].append(dict(state, method=method, **summary))
                if method == "predicted":
                    by_status = strata.assign(movers=workers*moved, increment=increment).groupby("occupation").agg(
                        n=("n", "sum"), workers=("workers", "sum"), movers=("movers", "sum"),
                        baseline_weekly_income=("predicted", "sum"), increment=("increment", "sum"))
                    by_status["gain_within_status_pct"] = 100 * by_status.increment / by_status.baseline_weekly_income
                    by_status["contribution_pp"] = 100 * by_status.increment / summary["baseline_weekly_income"]
                    np.testing.assert_allclose(by_status.contribution_pp.sum(), summary["gain_all_pct"], atol=1e-10)
                    for row in by_status.drop(columns="increment").reset_index().to_dict("records"):
                        outputs["by_status"].append(dict(key, rule=rule, **row))


def check_long_panel(people, cells, output_names):
    """Run the same engine with the published long-panel M2 slopes on identical 2025 workers."""
    archive = ROOT / "replication/status_output"
    coefficients = pd.read_csv(archive / "coefficients.csv").query("model == 'M2'")
    covariances = pd.read_csv(archive / "covariances.csv").query(
        "model == 'M2' and clustering == 'Sector-department'")
    historical = people.assign(eta_collapsed=reconstruct_2025_eta(people, coefficients, top=9))
    checked = {name: [] for name in output_names}
    # These screens depend only on 2025. Prior years enter the long-panel pooled_n30 screen.
    common_rules = {"unrestricted", "target_n30"}
    published = pd.read_csv(archive / "income_scenarios.csv").rename(columns={"support": "rule"})
    published = published.loc[published.rule.isin(common_rules) |
                              (published.scenario.eq(SMALL_FIRM) & published.rule.eq(LOCAL_CHECK))]
    published_scenarios = published.scenario.str.replace("_101", "_top", regex=False).unique()
    evaluate("collapsed", 9, "101+", historical, cells, coefficients, covariances,
             np.nan, checked, rules_to_check=common_rules | {LOCAL_CHECK}, scenarios=published_scenarios)
    rebuilt = pd.DataFrame(checked["results"])
    rebuilt["scenario"] = rebuilt.scenario.str.replace("_top", "_101", regex=False)
    compare = rebuilt.merge(published, on=["scenario", "rule", "method"], how="outer", indicator=True, validate="one_to_one")
    expected_scenarios = set(SCENARIOS) - {"all_to_top_same_formality"}
    expected_rows = 2 * (len(expected_scenarios) * len(common_rules) + 1)
    if set(published_scenarios) != expected_scenarios or len(compare) != expected_rows or not compare._merge.eq("both").all():
        raise ValueError("Incomplete historical M2 scenario comparison")
    for fresh, old in (("gain_all_pct", "gain_pct"), ("gain_movers_pct", "mover_gain_pct"),
                       ("effective_movers_share_pct", "moved_pct"), ("effective_movers", "moved_workers")):
        np.testing.assert_allclose(compare[fresh], compare[old], rtol=1e-11, atol=1e-10, equal_nan=True)
    return {"long_panel_benchmark_rows": len(compare),
            "max_long_panel_gain_difference_pp": (compare.gain_all_pct-compare.gain_pct).abs().max(),
            "long_panel_check": "Current seven-status 2008–25 M2 slopes and 2025 microdata reproduce the published gains and "
                                "movers for both baselines under the nationally estimable and 2025 minimum-30 rules, "
                                "as well as the observed-local-destination check for small firms."}


def check_size_only(results):
    """The formal and informal moves partition the joint assignment under each support rule."""
    keys = ["classification", "rule", "method"]
    indexed = results.set_index(["scenario"] + keys).sort_index()
    fields = ["intended_n", "intended_workers", "effective_movers_n", "effective_movers",
              "effective_movers_share_pct", "gain_all_pct"]
    parts = indexed.loc["formal_to_top", fields] + indexed.loc["informal_to_top", fields]
    joint = indexed.loc["all_to_top_same_formality", fields]
    pd.testing.assert_frame_equal(joint, parts, rtol=1e-12, atol=1e-10)
    return float((joint.gain_all_pct - parts.gain_all_pct).abs().max())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / "data/upper_tail_2021_2025.dta")
    parser.add_argument("--fitted", type=Path, default=ROOT / "build/upper_tail/fitted_2025.csv.gz")
    parser.add_argument("--model-output", type=Path, default=OUTPUT)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    people, cells, singleton_n = read_sample(args.data)
    people = add_predictions(people, args.fitted)
    coefficients = pd.read_csv(args.model_output / "pooled_coefficients.csv").query("model == 'M2'")
    covariances = pd.read_csv(args.model_output / "pooled_covariances.csv.gz").query(
        "model == 'M2' and clustering == 'Sector-department'")
    reported_cells = pd.read_csv(args.model_output / "pooled_cells.csv").query("n > 0")
    stats = pd.read_csv(args.model_output / "pooled_statistics.csv").query("model == 'M2'").set_index("classification")
    clusters = len(cells[LOCATION].drop_duplicates())
    critical = student_t.ppf(0.975, clusters-1)
    outputs = {name: [] for name in ("results", "support", "by_status", "destination_support")}
    eta_errors = {}
    for design, (top, label) in DESIGNS.items():
        model_stats = stats.loc[design]
        np.testing.assert_array_equal(model_stats[["n", "n_singletons", "clusters_sd"]],
                                      [cells.n.sum(), singleton_n, clusters])
        observed = destination_counts(cells, top).groupby(level=CELL).sum()
        reported = reported_cells.loc[reported_cells.classification.eq(design)].rename(columns={"size": "size_label",
                                                                                               "size_id": "size"})
        pd.testing.assert_series_equal(reported.set_index(CELL).n.sort_index(), observed, check_dtype=False,
                                       check_index_type=False)
        slopes = coefficients.loc[coefficients.classification.eq(design)]
        fitted_cells, _ = cell_coefficients(slopes, top)
        if not fitted_cells.index.isin(observed.index).all():
            raise ValueError("An estimated M2 cell is absent from the pooled microdata")
        eta = reconstruct_2025_eta(people, slopes, top)
        eta_errors[design] = np.max(np.abs(eta-people["eta_" + design].to_numpy()))
        if eta_errors[design] > 1e-9:
            raise ValueError("Reconstructed fitted values differ from the individual M2 export")
        evaluate(design, top, label, people, cells, slopes,
                 covariances.loc[covariances.classification.eq(design)], critical, outputs)
    # Exercise the absent-destination case even if every 2025 national target is identified.
    final, moved, locally_blocked = apply_support(np.array([0, 1, 2, 3]), np.array([1, -1, 0, 3]),
        np.array([True, True, True, False]), np.array([True, True, False, True]))
    np.testing.assert_array_equal(final, [1, 1, 2, 3])
    np.testing.assert_array_equal(moved, [True, False, False, False])
    np.testing.assert_array_equal(locally_blocked, [False, False, True, False])
    historical_check = check_long_panel(people, cells, outputs)
    frames = {name: pd.DataFrame(rows) for name, rows in outputs.items()}
    results = frames["results"]
    # Six general support rules plus one local-destination check for small firms, with two income baselines.
    expected_rows = len(DESIGNS) * (len(SCENARIOS) * 6 + 1) * 2
    if len(results) != expected_rows or results.duplicated(["classification", "scenario", "rule", "method"]).any():
        raise ValueError("Incomplete or repeated scenario evaluations")
    if results.groupby(["classification", "method"]).baseline_weekly_income.nunique().ne(1).any():
        raise ValueError("The all-worker income denominator varies by destination or support rule")
    partition_error = check_size_only(results)
    previous = pd.read_csv(ROOT / "replication/status_output/income_population.csv").iloc[0]
    np.testing.assert_allclose([len(people), people.fex.sum(), people.loc[people.formal.eq(0), "fex"].sum()],
                               previous[["n", "workers", "informal_workers"]], rtol=1e-12)
    observed = results.loc[results.method.eq("observed"), "baseline_weekly_income"]
    np.testing.assert_allclose(observed, observed.iloc[0], rtol=1e-13)
    args.output.mkdir(parents=True, exist_ok=True)
    for name, frame in frames.items():
        frame.to_csv(args.output / f"scenario_{name}.csv", index=False)
    checks = {
        "pooled_estimation_rows": int(cells.n.sum()), "excluded_singletons": singleton_n,
        "target_estimation_rows": len(people), "annualized_2025_workers": people.fex.sum(),
        "sector_department_clusters": clusters, "t_degrees_of_freedom": clusters-1,
        "scenario_rows": len(results), "max_person_vs_cell_difference_pp": results.aggregation_error_pp.abs().max(),
        "max_size_only_vs_formal_plus_informal_difference_pp": partition_error,
        "max_abs_2025_log_fitted_discrepancy": eta_errors, **historical_check,
        "population": "The same 2025 people and FEX_C18/12 weights as in the long-panel M2. Hours stay fixed.",
        "baseline": "All-worker gain is the change in weighted total real weekly income over the full baseline total. "
                    "Predicted income uses each model's exp(fitted log hourly income) times hours. A common smear "
                    "cancels. The observed sensitivity uses the same observed weekly income in both models and "
                    "preserves each worker's residual.",
        "destinations": "The small-firm assignment moves only informal own-account workers to formal private "
                        "salaried work in firms of 2–3. The main assignment includes all such workers. The local "
                        "check requires one observed destination worker in their sector and department in 2025. "
                        "A separate occupational comparison preserves size and "
                        "formality. The remaining scenarios fix occupation. Unidentified national cells and locally screened-out destinations "
                        "leave intended movers in their origin with their baseline income. They remain in every "
                        "all-worker denominator. Local screens count sector × department × occupation × size × "
                        "formality among estimation records. Target denotes 2025. Kish n is (sum w)^2/sum(w^2).",
        "inference": "95% delta-method intervals for all-worker gains use the sector–department clustered pooled M2 "
                     "cell covariance and a t critical value. Baseline incomes, hours, weights and assignments are fixed.",
        "measures": "Intended moves exclude workers already in the destination. Support percentages use expanded "
                    "intended movers as denominator. Effective-mover shares use the full expanded workforce. "
                    "Conditional mover gains use effective movers' baseline income. By-status contributions to "
                    "the aggregate predicted gain sum in percentage points."
    }
    (args.output / "scenario_validation.json").write_text(json.dumps(checks, indent=2, ensure_ascii=False) + "\n")
    print(results.loc[results.method.eq("predicted") & results.rule.isin(["unrestricted", "target_n30", LOCAL_CHECK]),
                      ["classification", "scenario", "rule", "gain_all_pct", "effective_movers_share_pct"]].to_string(index=False))


if __name__ == "__main__":
    main()
