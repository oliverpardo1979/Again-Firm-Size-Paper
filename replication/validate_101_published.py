"""Compare seven-status 101+ estimates with the paper and with the nine-code upstream fit.

Use --historical for the earlier, same-sample reference change against 8e279a1.
The seven-status check distinguishes exact invariances from changes in sample.
"""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
import io
import json
import math
from pathlib import Path
import re
import subprocess

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
BASELINE = "8e279a1af28574fae002f9cdb85dd54cca3357cd"
NINE_STATUS_101 = "0eede01ff59f0c439e4f5294484874b3588d90dc"
PUBLICATION_REPO = ROOT
ACTIVE_SECTIONS = None
SIZES = ("Solo", "2-3", "4-5", "6-10", "11-19", "20-30", "31-50", "51-100", "101+")
TOP = "101+"
STATUS = {"Private-sector employees": "1", "Government employees": "2",
          "Domestic workers": "3", "Own-account workers": "4", "Employers": "5",
          "Unpaid family workers": "6", "Unpaid workers, other households": "7",
          "Day laborers": "8", "Other workers": "9"}
MODELS = (("M1", "Common within status"), ("M2", "Formal"), ("M2", "Informal"))
CURRENT_PROFILE_COLUMNS = (("M1_no_formality", "Common within status"), *MODELS)
SD = "Sector-department"
CLUSTERS = (SD, "Sector", "Department", "Sector and department")


def frozen(path, revision=BASELINE):
    try:
        return subprocess.check_output(["git", "-C", str(PUBLICATION_REPO), "show", f"{revision}:{path}"],
                                       stderr=subprocess.PIPE)
    except (FileNotFoundError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"The historical comparison needs {revision}:{path}. "
                         "Use --publication-repository with a Git clone containing this revision.") from exc


def fit_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def old_csv(directory, name):
    data = frozen(f"replication/{directory}/{name}")
    if name.endswith(".gz"):
        data = gzip.decompress(data)
    return list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))


def indexed(rows, *fields):
    index = {tuple(r[f] for f in fields): r for r in rows}
    if len(index) != len(rows):
        raise ValueError(f"Nonunique index on {fields}")
    return index


def tex(name):
    data = ((ACTIVE_SECTIONS / (name + ".tex")).read_text(encoding="utf-8") if ACTIVE_SECTIONS is not None
            else frozen(f"Paper/sections/{name}.tex").decode("utf-8"))
    return [line.strip().rstrip("*").removesuffix(r"\\").strip() for line in data.splitlines()]


def panel(line):
    match = re.search(r"\\textit\{([^}]+)\}", line)
    return match[1] if match else None


def limits(printed):
    # The precise regression may be anywhere inside the printed rounding bin.
    found = re.search(r"-?\d+(?:\.\d+)?", printed.replace(",", ""))
    if found is None:
        raise ValueError(f"No number in {printed!r}")
    digits = found[0]
    if "<" in printed:
        return 0.0, math.nextafter(float(digits), 0)
    half = 0.5 * 10**(-len(digits.partition(".")[2]))
    return float(digits) - half, float(digits) + half


def pct_bounds(numerator, denominator):
    """Bounds for 100*(w_g/w_101-1) given independently rounded premiums."""
    low, high = (0.0, 0.0) if numerator is None else limits(numerator)
    den_low, den_high = limits(denominator)
    return 100 * (low - den_high) / (100 + den_high), 100 * (high - den_low) / (100 + den_low)


def reversed_premium(premium):
    return -100 * premium / (100 + premium)


class Checks:
    def __init__(self):
        self.counts = Counter()
        self.errors = []
        self.max_errors = defaultdict(float)

    def between(self, kind, key, actual, bounds):
        self.counts[kind] += 1
        low, high = bounds
        if not math.isfinite(actual) or actual < low - 1e-10 or actual > high + 1e-10:
            self.errors.append(f"{kind} {key}: {actual:.12g}, expected [{low:.12g}, {high:.12g}]")

    def exact(self, kind, key, actual, expected, tol=1e-7):
        error = abs(actual - expected)
        self.max_errors[kind] = max(self.max_errors[kind], error)
        self.between(kind, key, actual, (expected-tol, expected+tol))

    def printed(self, key, actual, token, kind="Printed estimates"):
        self.between(kind, key, float(actual), limits(token))


def benchmark(results, checks, historical=True):
    out = results / "regression_output"
    terms = {r["term"] for r in fit_csv(out/"coefficients.csv") if r["model"] == "common1"}
    if "tamano_empresa::Solo" not in terms or "tamano_empresa::101+" in terms:
        raise ValueError("common1 must be re-estimated with 101+ omitted in its design")
    fits = indexed(fit_csv(out/"contrasts.csv"), "model", "reference", "size", "parameter")
    tables = {"regression_firm_size_table_101_reference": "common",
              "regression_local_geography_robustness_101_reference_table": "geo_common",
              "regression_local_geography_formality_robustness_101_reference_table": "geo_interacted",
              "regression_formality_interaction_coefficients_101_reference": "simple",
              "regression_firm_size_trend_test_101_reference": "trend"}
    for table, family in tables.items():
        if not historical:
            table = table.replace("_101_reference", "")
            if family == "simple":
                table += "_table"
        lines = tex(table)
        group = None
        checked = 0
        for i, line in enumerate(lines):
            if panel(line) in ("Formal workers", "Informal workers"):
                group = panel(line).split()[0].lower()
            label, *cols = line.split(" & ")
            g = label.removeprefix("Firm size: ")
            if g not in SIZES[:-1]:
                continue
            if family == "geo_interacted":
                parameters = [(f"{family}{j}", group) for j in range(1, 5)]
                ses = [v.partition(r"{\scriptsize ")[2] for v in cols]
            elif family == "trend":
                parameters = [("trend", "common")]
                ses = [cols[1]]
            else:
                parameters = ([("simple", k) for k in ("informal", "interaction", "formal")]
                              if family == "simple" else [(f"{family}{j}", "common") for j in range(1, 5)])
                if family == "geo_common" and not historical:
                    names = ("geo_raw", "geo_worker", "geo_worker_formality", "geo_common3", "geo_common4")
                    parameters = [(name, "common") for name in names]
                ses = lines[i+1].lstrip("& ").split(" & ")
            for (model, parameter), printed, se in zip(parameters, cols, ses):
                key = (model, TOP, g, parameter)
                fit = fits[key]
                checks.printed(key, fit["estimate"], printed, "Benchmark coefficients from paper")
                checks.printed(key, fit["std.error"], se, "Benchmark SEs from paper")
                if family == "trend":
                    checks.printed(key, fit["p.value"], cols[2], "Trend p-values from paper")
                    checks.printed(key, 100 * math.expm1(17 * float(fit["estimate"])), cols[3])
                checked += 1
        if checked != {"common": 32, "geo_common": 32 if historical else 40, "geo_interacted": 64,
                       "simple": 24, "trend": 8}[family]:
            raise ValueError(f"Incomplete TeX coverage for {family}: {checked}")
    if not historical:
        return
    old = old_csv("regression_output", "contrasts.csv")
    for r in old:
        if r["reference"] == TOP:
            key = tuple(r[k] for k in ("model", "reference", "size", "parameter"))
            for col in ("estimate", "std.error", "conf.low", "conf.high"):
                checks.exact(f"Frozen benchmark {col} (log units)", key, float(fits[key][col]), float(r[col]))
    benchmark_annual(results, "regression_output", checks)


def benchmark_annual(results, directory, checks):
    old = indexed(old_csv(directory, "annual_profiles.csv"), "year", "group", "size")
    fresh = indexed(fit_csv(results/directory/"annual_profiles.csv"), "year", "group", "size")
    expected = {(y, f, g) for y, f, _ in old for g in SIZES[:-1]}
    if set(fresh) != expected or any(row.get("reference") != TOP for row in fresh.values()):
        raise ValueError(f"Incomplete 101+ annual profiles in {directory}")
    for (year, group, g), fit in fresh.items():
        key = (year, group, g)
        anchor = old[year, group, TOP]
        estimate = 0.0 if g == "Solo" else float(old[key]["estimate"])
        checks.exact(f"Frozen annual {directory} log-gaps", key, float(fit["estimate"]),
                     estimate - float(anchor["estimate"]))
        if g == "Solo":
            for new, previous, sign in (("std.error", "std.error", 1), ("conf.low", "conf.high", -1),
                                        ("conf.high", "conf.low", -1)):
                checks.exact(f"Frozen annual {directory} reverse-pair uncertainty", key+(new,),
                             float(fit[new]), sign * float(anchor[previous]))


def extensions(results, checks):
    benchmark_annual(results, "preferred_output", checks)
    endpoints = indexed(fit_csv(results/"preferred_output/endpoint_changes.csv"), "group", "size")
    published = defaultdict(dict)
    for line in tex("regression_preferred_endpoint_changes_table"):
        if panel(line) in ("Formal workers", "Informal workers"):
            group = panel(line).split()[0]
        label, *v = line.split(" & ")
        if label in SIZES:
            published[group][label] = v
    for group, values in published.items():
        for size in SIZES[:-1]:
            fresh = endpoints[group, size]
            for i, year in enumerate(("2008", "2025")):
                bounds = pct_bounds(None if size == "Solo" else values[size][i], values[TOP][i])
                checks.between("M0 endpoint percentages from paper", (group, size, year),
                               float(fresh["premium_"+year]), bounds)
            if size == "Solo":
                checks.printed(group, fresh["p.value"], values[TOP][3], "M0 endpoint p-values from paper")

    pred = indexed(fit_csv(results/"quadratic_output/category_predictions.csv"), "top", "group", "size")
    tests = indexed(fit_csv(results/"quadratic_output/restriction_tests.csv"), "top", "group", "clustering")
    for line in tex("regression_preferred_quadratic_sensitivity_table"):
        if panel(line):
            cl = panel(line).removesuffix(" clustering")
        top, *v = line.split(" & ")
        if top not in ("101", "150", "250"):
            continue
        for group, token in zip(("Formal", "Informal"), v[:2]):
            checks.between("Quadratic reverse predictions from paper", (top, group, cl),
                           float(pred[top, group, "Solo"]["premium"]), pct_bounds(None, token))
        for group, token in zip(("Formal", "Informal", "Joint"), v[2:]):
            checks.printed((top, group, cl), tests[top, group, cl]["p.value"], token,
                           "Quadratic restriction p-values from paper")
    inference_table(results, checks)


def inference_table(results, checks):
    directory = "inference_audit_output"
    archive = old_csv(directory, "conventional.csv")
    fresh = indexed(fit_csv(results/directory/"conventional.csv"), "contrast", "clustering")
    converted = {}
    for r in archive:
        label, cl = r["contrast"], r["clustering"]
        reverse = re.search(r"101\+/(solo|\d+-\d+)", label)
        sign = -1 if reverse else 1
        target = label
        if reverse:
            target = label[:reverse.start()] + reverse[1] + "/101+" + label[reverse.end():]
            if (target, cl) not in fresh:
                target = target.replace("solo/101+", "Solo/101+")
        fit = fresh[target, cl]
        converted[label, cl] = sign, fit
        for field, other, direction in (("estimate", "estimate", sign), ("se", "se", 1), ("p", "p", 1),
                                        ("low", "high" if reverse else "low", sign),
                                        ("high", "low" if reverse else "high", sign)):
            checks.exact(f"Frozen M0 inference {field}", (label, cl), float(fit[other]), direction*float(r[field]))
    for line in tex("regression_inference_clustering_table"):
        if panel(line):
            section = panel(line)[0]
            continue
        cells = line.split(" & ")
        if len(cells) != 6 or cells[0] == "Contrast":
            continue
        label = cells[0].replace("--", "-")
        if section == "A":
            label = label.replace("Formal minus informal, ", "Formal-minus-informal ")
        elif section == "B":
            label = "Formal-informal at " + label
        elif section == "C":
            label += " change 101+/solo 2008-2025"
        else:
            label += " elasticity"
        sign, fit = converted[label, SD]
        checks.printed(label, sign*float(fit["estimate"]), cells[1], "M0 inference estimates from paper")
        for cl, token in zip((SD, "Sector", "Department", "Two-way sector + department"), cells[2:]):
            checks.printed((label, cl), converted[label, cl][1]["p"], token, "M0 inference p-values from paper")


def descriptives(results, checks):
    fresh = indexed(fit_csv(results.parent/"Paper/tables/descriptive_core_size_2008_2025.csv"), "firm_size")
    anchor = next(line.split(" & ") for line in tex("descriptive_core_size_2008_2025_table")
                  if line.startswith(TOP + " & "))
    for line in tex("descriptive_core_size_2008_2025_table"):
        cols = line.split(" & ")
        if cols[0] not in (*SIZES, "All workers"):
            continue
        for col, year in [(3, "2008"), (4, "2025")]:
            key = (cols[0], year)
            lo, hi = limits(cols[col])
            denlo, denhi = limits(anchor[col])
            checks.printed(key, fresh[cols[0],][f"mean_income_{year}"], cols[col],
                           "Descriptive wage levels from paper")
            checks.between("Descriptive ratios from paper", key, float(fresh[cols[0],][f"wage_ratio_{year}"]),
                           (lo / denhi, hi / denlo) if cols[0] != TOP else (1.0, 1.0))


def printed_pooled(pooled, checks):
    for line in tex("status_premiums_table"):
        header = panel(line)
        if header and header.startswith("101+ relative to "):
            oldref = header.split(" to ")[1].replace("--", "-")
        label, *cols = line.split(" & ")
        if label in STATUS:
            for (model, group), token in zip(MODELS, cols):
                if token != "--":
                    key = (model, STATUS[label], group, TOP, oldref, SD)
                    fit = pooled[key]
                    checks.between("M1/M2 main table reverse percentages", key, float(fit["premium"]),
                                   pct_bounds(None, token))
                    stars = sum(float(fit["p"]) < cutoff for cutoff in (.1, .05, .01))
                    checks.exact("M1/M2 main table two-sided stars", key, stars, token.count("*"), 0)
    for oldref in ("Solo", "11-19"):
        groups = defaultdict(dict)
        for line in tex(f"status_profiles_{oldref.lower()}_table"):
            if panel(line) in STATUS:
                occ = STATUS[panel(line)]
            cols = line.split(" & ")
            if cols[0] in SIZES:
                for (model, group), printed in zip(MODELS, cols[1:]):
                    if printed != "--":
                        groups[occ, model, group][cols[0]] = printed
        for (occ, model, group), values in groups.items():
            if TOP not in values:
                continue
            for g in SIZES[:-1]:
                if g not in values and g != oldref:
                    continue
                key = (model, occ, group, TOP, g, SD)
                checks.between("M1/M2 re-based percentages from paper", key, float(pooled[key]["premium"]),
                               pct_bounds(values.get(g), values[TOP]))

    # Reversing an identical pair preserves a two-sided p-value. The same
    # shortcut does not recover a covariance between two distinct printed rows.
    for line in tex("status_clustering_table"):
        label, *v = line.split(" & ")
        if label in STATUS:
            for cl, token in zip(CLUSTERS[:2], v[3:]):
                key = ("M2", STATUS[label], v[1], TOP, v[0], cl)
                checks.printed(key, pooled[key]["p"], token, "M2 pooled p-values from paper")


def printed_endpoints(endpoints, checks):
    for line in tex("status_endpoint_clustering_table"):
        label, *v = line.split(" & ")
        if label not in STATUS or v[2] == "--":
            continue
        for cl, token in zip(CLUSTERS, v[4:]):
            key = (STATUS[label], str(int(v[1] == "F")), TOP, v[0], cl)
            fit = endpoints[key]
            checks.printed(key, fit["p"], token, "M2 joint endpoint p-values from paper")
            if cl == SD:
                for year, old in zip(("2008", "2025"), v[2:4]):
                    checks.between("M2 annual endpoint percentages from paper", (key, year),
                                   float(fit["premium_"+year]), pct_bounds(None, old))
    for line in tex("status_endpoint_table"):
        heading = panel(line)
        if heading and heading.startswith("101+ relative to "):
            oldref = heading.split(" to ")[1].replace("--", "-")
        group, *v = line.split(" & ")
        if group not in STATUS or v[1] == "--":
            continue
        key = (STATUS[group], str(int(v[0] == "Formal")), TOP, oldref, SD)
        fit = endpoints[key]
        change = reversed_premium(float(fit["premium_2025"])) - reversed_premium(float(fit["premium_2008"]))
        checks.printed(key, change, v[3], "M2 original percentage-point changes from paper")


def printed_counts(counts, checks):
    for line in tex("status_cells_table"):
        label, *v = line.split(" & ")
        if label not in STATUS:
            continue
        rows = [r for r in counts if r["occupation"] == STATUS[label]]
        actual = [sum(int(r["n"]) for r in rows)]
        by_cell = indexed(rows, "size", "formal")
        actual.extend(int(by_cell[g, f]["n"]) for g in ("Solo", TOP) for f in ("1", "0"))
        for n, printed in zip(actual, v):
            checks.exact("Estimation counts from paper", label, n, int(printed.replace(",", "")), 0)


def check_support(pooled, checks):
    by_status = indexed(old_csv("status_output", "status_size_cells.csv"), "occupation", "size_id")
    by_formality = indexed(old_csv("status_output", "cells_pooled.csv"), "occupation", "size_id", "formal")
    for key, row in pooled.items():
        model, occ, formality, ref, g, clustering = key
        if model == "M0" or ref != TOP or clustering != SD:
            continue
        for end, size in (("origin", TOP), ("destination", g)):
            size_id = str(SIZES.index(size)+1)
            source = (by_status.get((occ, size_id)) if model == "M1"
                      else by_formality[occ, size_id, str(int(formality == "Formal"))])
            for output, field in (("n", "n"), ("clusters", "clusters_sd")):
                expected = int(source[field]) if source else 0
                actual = float(row[output+"_"+end])
                checks.exact("Frozen support counts", (key, end, field), actual, expected, 0)


def printed_scenarios(out, checks):
    labels = {"Informal to formal, same size": "formalize_same_size", "Formal to formal 101+": "formal_to_101",
              "Informal to informal 101+": "informal_to_101", "All workers to formal 101+": "combined_formal_101",
              "All workers to 101+, same formality": "all_to_101_same_formality",
              "All workers to formal 101+ (M2)": "combined_formal_101"}
    scenarios = indexed(fit_csv(out/"income_scenarios.csv"), "scenario", "support", "method")
    for line in tex("income_counterfactuals_2025_table"):
        label, *cols = line.split(" & ")
        if label in labels:
            fit = scenarios[labels[label], "unrestricted", "predicted"]
            values = (float(fit["moved_workers"])/1e6, float(fit["mover_gain_pct"]), float(fit["gain_pct"]))
            for value, token in zip(values, cols):
                checks.printed(label, value, token, "M2 income scenarios from paper")
    support = indexed(fit_csv(out/"income_support.csv"), "scenario")
    for name in ("income_counterfactual_sensitivity_table", "income_counterfactual_support_table"):
        for line in tex(name):
            label, *cols = line.split(" & ")
            if label not in labels:
                continue
            sc = labels[label]
            if name == "income_counterfactual_sensitivity_table":
                values = [scenarios[sc, "unrestricted", method]["gain_pct"] for method in ("predicted", "observed")]
            else:
                values = [support[sc,]["absent_2025_pct"]]
                values.extend(scenarios[sc, rule, "predicted"]["gain_pct"]
                              for rule in ("unrestricted", "pooled_n30", "target_n30"))
            for value, token in zip(values, cols):
                checks.printed(label, value, token, "M2 income scenarios from paper")
    contributions = indexed(fit_csv(out/"income_by_status.csv"), "scenario", "occupation")
    for line in tex("status_income_contributions_table"):
        label, *cols = line.split(" & ")
        if label in STATUS:
            fit = contributions["combined_formal_101", STATUS[label]]
            values = (float(fit["workers"])/1e6, float(fit["gain_pct"]), float(fit["contribution_pp"]))
            for value, token in zip(values, cols):
                checks.printed(label, value, token, "M2 income scenarios from paper")


def m0_scenarios(results, checks):
    fields = ("scenario", "support", "method", "metric", "population")
    old = indexed(old_csv("output", "scenario_results.csv"), *fields)
    new = indexed(fit_csv(results/"output/scenario_results.csv"), *fields)
    if set(old) != set(new):
        raise ValueError("M0 scenario cells differ from the publication")
    for key, archived in old.items():
        for field in ("gain_pct", "ci_low_pct", "ci_high_pct"):
            checks.exact(f"Frozen M0 scenario {field} (pp)", key, float(new[key][field]), float(archived[field]))
    paper = " ".join(tex("status_income_results"))
    value = re.search(r"([\d.]+) percent obtained under M0", paper)
    if value is None:
        raise ValueError("Missing M0 joint scenario in the frozen manuscript")
    key = ("combined_formal_101", "unrestricted", "predicted_common_smear", "weekly", "all")
    checks.printed(key, new[key]["gain_pct"], value[1], "M0 joint scenario from paper")


def old_terms(model, occ, g, group, year=None):
    """Nonzero entries of a cell vector in the frozen model's design."""
    f = int(group in ("1", "Formal"))
    if model == "M0":
        if g == "Solo":
            return ()
        size = "tamano_empresa::" + g
        return (size, "formal:" + size) if f else (size,)
    code = f"o{occ}_g{SIZES.index(g)+1:02d}"
    if model == "M1":
        return () if code == "o1_g05" else ("os::" + code,)
    code += f"_f{f}"
    if code == "o1_g05_f1":
        return ()
    return ("osf::" + code,) if year is None else (f"cell_year::y{year}_" + code,)


def exact_contrasts(bundle, fits, checks):
    """A second, full-precision check uses the frozen regression covariance.

    A 95% interval for g vs 101+ requires their covariance when both are
    estimated relative to a third size. Printed marginal intervals alone do
    not contain it.
    """
    from scipy.stats import t

    ep = bundle == "joint endpoints"
    b = {}
    for r in old_csv("status_output", "endpoint_coefficients.csv" if ep else "coefficients.csv"):
        b[r.get("model", "endpoints"), r["term"]] = float(r["coefficient"])
    V = {}
    for r in old_csv("status_output", "endpoint_covariances.csv.gz" if ep else "covariances.csv"):
        V[r.get("model", "endpoints"), r["clustering"], r["term1"], r["term2"]] = float(r["covariance"])
    # The pooled R export includes empty pairs explicitly, the independent
    # microdata solver exports only identified pairs. Both must contain every
    # contrast that exists in the old fully estimated cell design.
    expected = set()
    for key, fit in fits.items():
        if fit["reference"] != TOP:
            continue
        model = fit.get("model", "endpoints")
        group = fit.get("formality", fit.get("formal"))
        terms = Counter()
        for yr, sign in ([(2008, -1), (2025, 1)] if ep else [(None, 1)]):
            for g, direction in ((fit["size"], sign), (TOP, -sign)):
                for name in old_terms(model, fit["occupation"], g, group, yr):
                    if (model, name) not in b and name.startswith("formal:"):
                        name = name.removeprefix("formal:") + ":formal"
                    terms[name] += direction
        if any((model, term) not in b for term in terms):
            if fit["log_gap"] != "NA":
                checks.errors.append(f"Unavailable archived cell returned a numeric contrast: {key}")
            else:
                checks.counts["Unidentified contrasts left missing"] += 1
            continue
        if fit["log_gap"] == "NA":
            checks.errors.append(f"Estimable archived contrast dropped: {key}")
            continue
        est = sum(weight * b[model, term] for term, weight in terms.items())
        variance = sum(a * c * V[model, fit["clustering"], t1, t2]
                       for t1, a in terms.items() for t2, c in terms.items())
        se = math.sqrt(max(0, variance))
        critical = t.ppf(.975, int(fit["df"]))
        for field, value in (("log_gap", est), ("se", se), ("ci_low", est-critical*se),
                             ("ci_high", est+critical*se)):
            actual = float(fit[field])
            if field.startswith("ci_"):
                actual = math.log1p(actual / 100)
            checks.exact(f"Frozen {bundle} {field} (log units)", key, actual, value)
        expected.add(key)
    prior_statuses = {o for o in STATUS.values() if o not in ("6", "7")}
    if not ep:
        expected_keys = {(model, occ, f, TOP, g, cl) for model, occupations, groups in (
            ("M0", ["0"], ["Formal", "Informal"]),
            ("M1", prior_statuses, ["Common within status"]),
            ("M2", prior_statuses, ["Formal", "Informal"]))
            for occ in occupations for f in groups for g in SIZES[:-1] for cl in CLUSTERS[:2]}
    else:
        expected_keys = {(occ, f, TOP, g, cl) for occ in prior_statuses for f in ("0", "1")
                         for g in SIZES[:-1] for cl in CLUSTERS
                         if all(("endpoints", name) in b for year in (2008, 2025) for size in (g, TOP)
                                for name in old_terms("endpoints", occ, size, f, year))}
    if expected != expected_keys:
        raise ValueError(f"Different estimable {bundle} cells from the historical fit: {expected ^ expected_keys}")


def exact_annual(annual, checks):
    # Annual covariance matrices were not archived. Point differences can use
    # a common old anchor. SEs and intervals can be tested on exactly reversed pairs.
    old = indexed(old_csv("status_output", "annual_profiles.csv"), "year", "occupation", "formal", "reference", "size")
    new = indexed(annual, "year", "occupation", "formal", "reference", "size")
    compared = set()
    for prefix in {key[:3] for key in old}:
        for ref in ("Solo", "11-19"):
            den = old.get(prefix + (ref, TOP))
            if den is None:
                continue
            for g in SIZES[:-1]:
                num = old.get(prefix + (ref, g))
                if num is None and g != ref:
                    continue
                key = prefix + (TOP, g)
                r = new[key]
                compared.add(key)
                point = (float(num["log_gap"]) if num else 0) - float(den["log_gap"])
                checks.exact("Frozen annual log-gap", prefix+(g,ref), float(r["log_gap"]), point)
                if g == ref:
                    checks.exact("Frozen annual reverse-pair SE", key, float(r["se"]), float(den["se"]))
                    for field, prior in (("ci_low", "ci_high"), ("ci_high", "ci_low")):
                        checks.exact("Frozen annual reverse-pair CI (log units)", (key,field),
                                     math.log1p(float(r[field])/100), -math.log1p(float(den[prior])/100))
    checks.counts["Distinct annual estimates verified"] = len(compared)
    checks.counts["Annual estimates absent from both archived normalizations"] = sum(
        r["reference"] == TOP for r in annual) - len(compared)


def status(results, checks):
    out = results/"status_output"
    m2_terms = {r["term"] for r in fit_csv(out/"coefficients.csv") if r["model"] == "M2"}
    if "osf::o1_g05_f1" not in m2_terms or "osf::o1_g09_f1" in m2_terms:
        raise ValueError("M2 must be re-estimated with private formal 101+ as the omitted cell")
    pooled = indexed(fit_csv(out/"contrasts.csv"), "model", "occupation", "formality", "reference", "size", "clustering")
    endpoints = indexed(fit_csv(out/"endpoint_changes.csv"), "occupation", "formal", "reference", "size", "clustering")
    printed_pooled(pooled, checks)
    printed_endpoints(endpoints, checks)
    printed_counts(fit_csv(out/"cells_pooled.csv"), checks)
    check_support(pooled, checks)
    printed_scenarios(out, checks)
    exact_contrasts("pooled", pooled, checks)
    exact_contrasts("joint endpoints", endpoints, checks)
    exact_annual(fit_csv(out/"annual_profiles.csv"), checks)


def direct(results, checks):
    """Optional separate FWL fit with the same person-level observations."""
    data = fit_csv(results/"contrasts.csv")
    pooled = indexed(data, "model", "occupation", "formality", "reference", "size", "clustering")
    annual = fit_csv(results/"annual_profiles.csv")
    if {r["reference"] for r in data} != {TOP}:
        raise ValueError("Direct FWL output must use only 101+ as its reference")
    sample = [r for r in fit_csv(results/"model_statistics.csv") if r["model"] in ("M0", "M1", "M2")]
    if len(sample) != 3 or any(int(r["n"]) != 5426174 for r in sample):
        raise ValueError("The direct FWL fit is not the complete published sample")
    printed_pooled(pooled, checks)
    check_support(pooled, checks)
    exact_contrasts("pooled", pooled, checks)
    exact_annual(annual, checks)
    endpoints = indexed(fit_csv(results/"endpoint_changes.csv"),
                        "occupation", "formal", "reference", "size", "clustering")
    printed_endpoints(endpoints, checks)
    exact_contrasts("joint endpoints", endpoints, checks)


PAID_STATUS = {label: code for label, code in STATUS.items() if code not in ("6", "7")}


def prior_101(directory, name):
    return pd.read_csv(io.BytesIO(frozen(f"replication/{directory}/{name}.csv", NINE_STATUS_101)))


def current_descriptives(repo, checks):
    core = indexed(fit_csv(repo/"Paper/tables/descriptive_core_size_2008_2025.csv"), "firm_size")
    fields = ["employment_share_2008", "employment_share_2025", "mean_income_2008", "mean_income_2025",
              "wage_ratio_2008", "wage_ratio_2025", "annualized_change"]
    for line in tex("descriptive_core_size_2008_2025_table"):
        size, *tokens = line.split(" & ")
        if (size,) not in core:
            continue
        for field, token in zip(fields, tokens, strict=True):
            value = float(core[size,][field]) * (100 if field.startswith("employment_share") else 1)
            checks.printed((size, field), value, token, "Current descriptive size table")
    by_status = indexed(fit_csv(repo/"Paper/tables/descriptive_status_2008_2025.csv"), "status", "anio")
    expected = set(PAID_STATUS) | {"All workers"}
    rows = tex("descriptive_status_2008_2025_table")
    panel_b = next(i for i, line in enumerate(rows) if (panel(line) or "").startswith("Panel B."))
    seen = set()
    for line in rows[:panel_b]:
        label, *tokens = line.split(" & ")
        if label not in expected:
            if label in STATUS:
                raise ValueError(f"Excluded status in the current descriptive table: {label}")
            continue
        seen.add(label)
        for (field, year), token in zip([(f, y) for f in ("employment_share", "formal_share", "mean_income")
                                        for y in ("2008", "2025")], tokens, strict=True):
            value = float(by_status[label, year][field]) * (1 if field == "mean_income" else 100)
            checks.printed((label, year, field), value, token, "Current descriptive employment-status table")
    if seen != expected or set(row[0] for row in by_status) != expected:
        raise ValueError("Descriptive sample must contain every included employment status and the all-worker total")

    tables = repo/"Paper/tables"
    formality = indexed(fit_csv(tables/"descriptive_wage_by_formality_year_size.csv"),
                        "anio", "formal_worker", "tamano_empresa")
    status = indexed(fit_csv(tables/"descriptive_wage_by_status_year_size.csv"),
                     "anio", "status", "tamano_empresa")
    joint = indexed(fit_csv(tables/"descriptive_wage_by_status_formality_year_size.csv"),
                    "anio", "status", "formal_worker", "tamano_empresa")

    def mean_income(label, formal, size):
        if label == "All workers":
            if formal is None:
                return float(core[size,]["mean_income_2025"])
            return float(formality["2025", formal, size]["mean_income"])
        if formal is None:
            return float(status["2025", label, size]["mean_income"])
        return float(joint["2025", label, formal, size]["mean_income"])

    gap_rows = [line.split(" & ") for line in rows[panel_b:] if line.split(" & ")[0] in expected]
    if [row[0] for row in gap_rows] != ["All workers", "Private-sector employees", "Own-account workers"]:
        raise ValueError("Unexpected status rows in Panel B of the descriptive employment-status table")
    for label, *tokens in gap_rows:
        for formal, token in zip((None, "1", "0"), tokens, strict=True):
            gap = 100 * (1 - mean_income(label, formal, "Solo") / mean_income(label, formal, TOP))
            checks.printed((label, formal), gap, token, "2025 unadjusted hourly earnings gaps")


def current_profiles(out, checks):
    pooled = indexed(fit_csv(out/"contrasts.csv"), "model", "occupation", "formality", "reference", "size", "clustering")
    def reportable(key):
        row = pooled.get(key)
        return (row is not None and row["premium"] != "NA" and
                min(float(row["n_origin"]), float(row["n_destination"])) >= 30 and
                min(float(row["clusters_origin"]), float(row["clusters_destination"])) >= 10 and
                (key[4] != "Solo" or key[1] not in ("2", "5")))
    for table in ("status_premiums_table", "status_profiles_101_table"):
        seen = set()
        for line in tex(table):
            heading = panel(line)
            label, *tokens = line.split(" & ")
            if heading:
                if table == "status_premiums_table":
                    size = heading.split(" relative to ")[0].replace("--", "-")
                elif heading in PAID_STATUS:
                    occ = PAID_STATUS[heading]
                elif heading in STATUS:
                    raise ValueError(f"Excluded status panel: {heading}")
                continue
            if table == "status_profiles_101_table" and "Insufficient observations or clusters" in line:
                for model, f in CURRENT_PROFILE_COLUMNS:
                    for g in SIZES[:-1]:
                        key = (model, occ, f, TOP, g, SD)
                        checks.exact("Current employment-status publication support", key, int(reportable(key)), 0, 0)
                        seen.add(key)
                continue
            if table == "status_premiums_table" and label in PAID_STATUS:
                occ = PAID_STATUS[label]
            elif table == "status_profiles_101_table" and label in SIZES[:-1]:
                size = label
            else:
                continue
            for (model, f), token in zip(CURRENT_PROFILE_COLUMNS, tokens, strict=True):
                key = (model, occ, f, TOP, size, SD)
                row = pooled.get(key)
                show = reportable(key)
                checks.exact("Current employment-status publication support", key, int(token != "--"), int(show), 0)
                if show:
                    checks.printed(key, row["premium"], token, "Current employment-status percentage gaps")
                    stars = sum(float(row["p"]) < level for level in (.1, .05, .01))
                    checks.exact("Current employment-status significance stars", key, token.count("*"), stars, 0)
                seen.add(key)
        expected_n = len(PAID_STATUS)*len(CURRENT_PROFILE_COLUMNS)*(2 if table == "status_premiums_table" else len(SIZES)-1)
        if len(seen) != expected_n:
            raise ValueError(f"Current table omitted or repeated an employment category or size in {table}")
    endpoints = indexed(fit_csv(out/"endpoint_changes.csv"), "occupation", "formal", "reference", "size", "clustering")
    for line in tex("status_endpoint_table"):
        heading = panel(line)
        if heading:
            size = heading.split(" relative to ")[0].replace("--", "-")
        label, *tokens = line.split(" & ")
        if label in PAID_STATUS and tokens[1] != "--":
            key = (PAID_STATUS[label], str(int(tokens[0] == "Formal")), TOP, size, SD)
            row = endpoints[key]
            first, last = (float(row["premium_"+year]) for year in ("2008", "2025"))
            for number, token in zip((first, last, last-first, row["p"]), tokens[1:], strict=True):
                checks.printed(key, number, token, "Current M2 joint endpoint results")
    for line in tex("status_endpoint_clustering_table"):
        label, *tokens = line.split(" & ")
        if label in PAID_STATUS and tokens[2] != "--":
            for cl, token in zip(CLUSTERS, tokens[4:], strict=True):
                key = (PAID_STATUS[label], str(int(tokens[1] == "F")), TOP, tokens[0], cl)
                checks.printed(key, endpoints[key]["p"], token, "Current M2 endpoint clustering p-values")


def current_extensions(results, checks):
    fits = indexed(fit_csv(results/"preferred_output/endpoint_changes.csv"), "group", "size")
    for line in tex("regression_preferred_endpoint_changes_table"):
        if panel(line):
            group = panel(line).split()[0]
        size, *tokens = line.split(" & ")
        if size in SIZES[:-1]:
            row = fits[group, size]
            first, last = float(row["premium_2008"]), float(row["premium_2025"])
            for value, token in zip((first, last, last-first, row["p.value"]), tokens, strict=True):
                checks.printed((group, size), value, token, "Current M0 endpoint results")
    pred = indexed(fit_csv(results/"quadratic_output/category_predictions.csv"), "top", "group", "size")
    tests = indexed(fit_csv(results/"quadratic_output/restriction_tests.csv"), "top", "group", "clustering")
    for line in tex("regression_preferred_quadratic_sensitivity_table"):
        if panel(line):
            cl = SD if "region" in panel(line).lower() else "Sector"
        top, *tokens = line.split(" & ")
        if top in ("101", "150", "250"):
            values = [pred[top, f, "Solo"]["premium"] for f in ("Formal", "Informal")]
            values.extend(tests[top, f, cl]["p.value"] for f in ("Formal", "Informal", "Joint"))
            for value, token in zip(values, tokens, strict=True):
                checks.printed((top, cl), value, token, "Current quadratic sensitivity")


def current_scenarios(results, checks):
    printed_scenarios(results/"status_output", checks)
    keys = ["scenario", "support", "method", "metric", "population"]
    fresh = pd.read_csv(results/"output/scenario_results.csv").set_index(keys).sort_index()
    old = prior_101("output", "scenario_results").set_index(keys).sort_index()
    pd.testing.assert_index_equal(fresh.index, old.index)
    fields = ["moved_worker_share_pct", "denominator_worker_share_pct"]
    np.testing.assert_allclose(fresh[fields], old[fields], rtol=1e-11, atol=1e-10)
    checks.counts["Identical 2025 M0 scenario worker shares"] = 2 * len(fresh)
    prose = " ".join(tex("status_income_results"))
    matches = re.findall(r"([\d.]+) percent under M0 and ([\d.]+) percent under M2", prose)
    if len(matches) != 2:
        raise ValueError("Expected predicted and observed comparisons for the joint M0/M2 scenario")
    by_m2 = indexed(fit_csv(results/"status_output/income_scenarios.csv"), "scenario", "support", "method")
    for (m0, m2), method, observed in zip(matches, ("predicted_common_smear", "observed_residual_preserved"),
                                         ("predicted", "observed"), strict=True):
        key = ("combined_formal_101", "unrestricted", method, "weekly", "all")
        checks.printed(key, fresh.loc[key, "gain_pct"], m0, "Current M0 scenario quoted in text")
        checks.printed(key, by_m2["combined_formal_101", "unrestricted", observed]["gain_pct"], m2,
                       "Current M2 scenario quoted in text")
    return float((fresh.gain_pct-old.gain_pct).abs().max())


def reconcile_universes(out, checks, direct_fit):
    """Exact checks use common cell counts, unchanged years, and saturated-cell identities."""
    original = prior_101("status_output", "cells_by_year")
    original_n = original.groupby("anio").n.sum()
    eligible = original.loc[original.occupation.isin([int(i) for i in PAID_STATUS.values()])]
    eligible_n = eligible.groupby("anio").n.sum()
    sample = pd.read_csv(out/"model_statistics.csv")
    assert set(sample.model) == {"M0", "M1_no_formality", "M1", "M2"} and set(sample.n) == {int(eligible_n.sum())}
    note = re.search(r"All use ([\d,]+) observations", " ".join(tex("status_premiums_table")))
    if not note:
        raise ValueError("Missing estimation sample in the pooled status table")
    checks.exact("Current reported estimation sample", "pooled models", int(note[1].replace(",", "")), int(eligible_n.sum()), 0)
    counts = eligible.groupby(["occupation", "size_id", "formal"]).n.sum()
    seen = set()
    for line in tex("status_cells_table"):
        label, *tokens = line.split(" & ")
        if label in STATUS:
            if label not in PAID_STATUS:
                raise ValueError(f"Excluded status in the estimation counts table: {label}")
            occ = int(PAID_STATUS[label])
            by_cell = counts.loc[occ]
            values = [by_cell.sum(), *[by_cell.get((size, f), 0) for size in (1,9) for f in (1,0)]]
            for value, token in zip(values, tokens, strict=True):
                checks.exact("Current printed employment-cell counts", label, int(token.replace(",", "")), int(value), 0)
            seen.add(label)
    if seen != set(PAID_STATUS):
        raise ValueError("Incomplete employment categories in the estimation counts table")
    if direct_fit:
        current_n = pd.read_csv(out/"annual_statistics.csv").set_index("year").n
    else:
        cells = pd.read_csv(out/"cells_by_year.csv")
        assert set(cells.loc[cells.n.gt(0), "occupation"]) == set(eligible.occupation)
        keys = ["anio", "occupation", "formal", "size_id"]
        original_cells = eligible.loc[eligible.n.gt(0)].set_index(keys).sort_index()
        current_cells = cells.loc[cells.n.gt(0)].set_index(keys).sort_index()
        pd.testing.assert_index_equal(current_cells.index, original_cells.index)
        np.testing.assert_array_equal(current_cells.n, original_cells.n)
        np.testing.assert_allclose(current_cells.workers, original_cells.workers, rtol=1e-10, atol=1e-9)
        checks.counts["Unchanged employment-size-formality-year cell counts and weights"] = len(current_cells)
        current_n = cells.groupby("anio").n.sum()
    np.testing.assert_array_equal(current_n.reindex(eligible_n.index), eligible_n)
    removed = original.loc[~original.occupation.isin(eligible.occupation.unique()) & original.n.gt(0)]
    singleton = removed.groupby(["anio","occupation","formal","size_id"]).n.sum()
    assert singleton.eq(1).all(), "The affected annual intercepts no longer identify individual excluded workers"
    keys = ["year", "occupation", "formal", "reference", "size"]
    previous = prior_101("status_output", "annual_profiles").set_index(keys).sort_index()
    current = pd.read_csv(out/"annual_profiles.csv").set_index(keys).sort_index()
    pd.testing.assert_index_equal(current.index, previous.index)
    # Each excluded person was the sole member of their annual M2 cell. Dropping that saturated
    # intercept leaves retained fitted contrasts intact. The cluster correction changes (N-1).
    factors = np.sqrt((eligible_n-1)/(original_n-1)).reindex(current.index.get_level_values("year")).to_numpy()
    np.testing.assert_allclose(current.log_gap, previous.log_gap, rtol=0, atol=1e-9)
    np.testing.assert_allclose(current.se, previous.se*factors, rtol=1e-8, atol=1e-9)
    checks.counts["Annual M2 same coefficients and predicted finite-sample SE adjustment"] = len(current)
    differences = {"upstream_estimation_observations": int(original_n.sum()), "current_estimation_observations": int(current_n.sum()),
                   "affected_years": {str(y): int(n) for y,n in (original_n-eligible_n).items() if n},
                   "annual_max_log_gap_difference": float((current.log_gap-previous.log_gap).abs().max()),
                   "annual_max_adjusted_se_difference": float(np.max(np.abs(current.se-previous.se*factors)))}
    for table, keys in (("contrasts", ["model", "occupation", "formality", "reference", "size", "clustering"]),
                        ("endpoint_changes", ["occupation", "formal", "reference", "size", "clustering"])):
        left = pd.read_csv(out/(table+".csv")).dropna(subset=["log_gap"]).set_index(keys).sort_index()
        right = prior_101("status_output", table).dropna(subset=["log_gap"]).set_index(keys).sort_index()
        if table == "contrasts":
            # The nine-code paper did not estimate the specification without a formality control.
            left = left.loc[left.index.get_level_values("model") != "M1_no_formality"]
        pd.testing.assert_index_equal(left.index, right.index)
        differences[table+"_maximum_change"] = (left[["log_gap","se","p","premium"]]-
                                                right[["log_gap","se","p","premium"]]).abs().max().to_dict()
    return differences


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, required=True,
                        help="replication directory populated by the new fits")
    parser.add_argument("--scope", choices=("benchmark", "extensions", "status", "descriptives", "scenarios", "direct", "all"), default="all",
                        help="For direct, pass the independent FWL output directory as --results")
    parser.add_argument("--json", type=Path, help="optional file for the aggregate check result")
    parser.add_argument("--historical", action="store_true",
                        help="run the original same-sample nine-code reference change against 8e279a1")
    parser.add_argument("--publication-repository", type=Path, default=ROOT,
                        help="Git clone containing the frozen publication commit")
    args = parser.parse_args()
    PUBLICATION_REPO = args.publication_repository
    checks = Checks()
    summary = {}
    if args.historical:
        scopes = {"benchmark": benchmark, "extensions": extensions, "status": status,
                  "descriptives": descriptives, "scenarios": m0_scenarios, "direct": direct}
        for name in (("benchmark", "extensions", "status", "descriptives", "scenarios") if args.scope == "all" else (args.scope,)):
            scopes[name](args.results, checks)
    else:
        ACTIVE_SECTIONS = ROOT/"Paper/sections"
        if args.scope in ("benchmark", "all"):
            benchmark(args.results, checks, historical=False)
        if args.scope in ("extensions", "all"):
            current_extensions(args.results, checks)
        if args.scope in ("descriptives", "all"):
            current_descriptives(ROOT, checks)
        if args.scope in ("scenarios", "all"):
            summary["max_change_to_m0_scenario_gain_pp"] = current_scenarios(args.results, checks)
        if args.scope in ("status", "direct", "all"):
            out = args.results if args.scope == "direct" else args.results/"status_output"
            current_profiles(out, checks)
            summary["nine_to_seven_status_reconciliation"] = reconcile_universes(out, checks, args.scope == "direct")
        summary["comparison"] = "Current published rounding and seven-status microdata fits. Pooled and joint " \
                                "estimate changes relative to the nine-code study are reported separately."
    summary.update({"publication_commit": BASELINE if args.historical else NINE_STATUS_101,
               "population": "nine-code historical reparametrization" if args.historical else "seven paid statuses",
               "scope": args.scope, "checks": dict(checks.counts),
               "max_absolute_errors": dict(checks.max_errors), "mismatch_count": len(checks.errors),
               "first_mismatches": checks.errors[:20], "result": "FAIL" if checks.errors else "PASS"})
    text = json.dumps(summary, indent=2, allow_nan=False)
    if args.json:
        args.json.write_text(text+"\n", encoding="utf-8")
    print(text)
    raise SystemExit(bool(checks.errors))
