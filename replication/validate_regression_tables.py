"""Read the LaTeX back and compare every regression-table row with aggregate outputs."""
import csv
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "replication/regression_output"
SIZES = ["Solo", "2-3", "4-5", "6-10", "11-19", "20-30", "31-50", "51-100", "101+"]
count = 0


def read(name):
    with (OUT / f"{name}.csv").open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


contrasts = {(r["model"], r["reference"], r["size"], r["parameter"]): r for r in read("contrasts")}
coefficients = {(r["model"], r["term"]): r for r in read("coefficients")}
models = {r["model"]: r for r in read("models")}


def lines(file):
    return (ROOT / "Paper/sections" / file).read_text(encoding="utf-8").splitlines()


def row_at(text, label):
    found = [i for i, line in enumerate(text) if line.split("&")[0].strip() == label]
    assert len(found) == 1, (label, found)
    return found[0]


def cells(text):
    return [c.strip().removesuffix(r"\\").strip() for c in text.split("&")]


def expected_stars(r):
    p = float(r["p.value"])
    return "***" if p < .01 else "**" if p < .05 else "*" if p < .1 else ""


def check_coef(cell, row):
    global count
    match = re.match(r"(-?\d+\.\d+)(\**)", cell)
    assert match, cell
    assert abs(float(match[1])-float(row["estimate"])) <= .000500001, (cell, row)
    assert match[2] == expected_stars(row), (cell, row)
    count += 1


def check_se(cell, row):
    match = re.search(r"\((\d+\.\d+)\)", cell)
    assert match and abs(float(match[1])-float(row["std.error"])) <= .000500001, (cell, row)


def check_p(cell, row):
    p = float(row["p.value"])
    if "<" in cell:
        assert p < .001
    else:
        assert abs(float(cell)-p) <= .000500001, (cell, p)


def check_model_stats(text, names):
    ns = cells(text[row_at(text, "Observations")])
    r2s = cells(text[row_at(text, "$R^2$")])
    assert len(ns) == len(r2s) == len(names) + 1
    for j, name in enumerate(names, 1):
        model = models[name]
        assert int(ns[j].replace(",", "")) == int(model["n"]), (name, ns)
        assert abs(float(r2s[j])-float(model["r2"])) <= .000500001, (name, r2s)


ref = "101+"
for family in ["common", "geo_common"]:
    file = "regression_firm_size_table.tex" if family == "common" else "regression_local_geography_robustness_table.tex"
    text = lines(file)
    names = [f"{family}{j}" for j in range(1, 5)]
    if family == "geo_common":
        names = ["geo_raw", "geo_worker", "geo_worker_formality", "geo_common3", "geo_common4"]
        assert any(cells(line) == ["", "(1)", "(2)", "(3)", "(4)", "(5)"] for line in text)
        for label, expected in (
            ("Worker characteristics ($X_i$)", ["No", "Yes", "Yes", "Yes", "Yes"]),
            ("Formality control", ["No", "No", "Yes", "Yes", "Yes"]),
            ("Status in employment", ["No", "No", "No", "No", "Yes"]),
            ("Fixed effects", ["None", "None", "None", r"$s\times d\times t$", r"$s\times d\times t$"]),
        ):
            assert cells(text[row_at(text, label)])[1:] == expected, label
    check_model_stats(text, names)
    for size in (s for s in SIZES if s != ref):
        index = row_at(text, f"Firm size: {size}")
        cs, ses = cells(text[index]), cells(text[index+1])
        assert len(cs) == len(ses) == len(names) + 1
        for j, name in enumerate(names, 1):
            r = contrasts[name, ref, size, "common"]
            check_coef(cs[j], r)
            check_se(ses[j], r)
text = lines("regression_formality_interaction_coefficients_table.tex")
for size in (s for s in SIZES if s != ref):
    index = row_at(text, size)
    cs, ses = cells(text[index]), cells(text[index+1])
    for j, parameter in enumerate(["informal", "interaction", "formal"], 1):
        r = contrasts["simple", ref, size, parameter]
        check_coef(cs[j], r)
        check_se(ses[j], r)
text = lines("regression_local_geography_formality_robustness_table.tex")
check_model_stats(text, [f"geo_interacted{j}" for j in range(1, 5)])
group = "informal"
for line in text:
    if r"\textit{Formal workers}" in line:
        group = "formal"
    if line.strip().startswith("Firm size:"):
        cs = cells(line)
        size = cs[0].split(": ")[1]
        for j in range(1, 5):
            r = contrasts[f"geo_interacted{j}", ref, size, group]
            check_coef(cs[j], r)
            check_se(cs[j], r)
text = lines("regression_firm_size_trend_test.tex")
for size in (s for s in SIZES if s != ref):
    cs = cells(text[row_at(text, size)])
    r = contrasts["trend", ref, size, "common"]
    assert abs(float(cs[1])-float(r["estimate"])) <= .000050001
    assert abs(float(cs[2].strip("()"))-float(r["std.error"])) <= .000050001
    check_p(cs[3], r)
    assert abs(float(cs[4].replace(r"\%", ""))-100*math.expm1(17*float(r["estimate"]))) <= .050001
text = lines("regression_formal_101_contrasts_table.tex")
for r in read("formal_101_contrasts"):
    cs = cells(text[row_at(text, "Solo workers" if r["size"] == "Solo" else r["size"])])
    assert abs(float(cs[1].replace(r"\%", ""))-float(r["premium"])) <= .050001
    check_p(cs[2], r)
text = lines("regression_formality_gap_by_size_table.tex")
for r in read("formal_informal_gaps"):
    if r["model"] != "simple":
        continue
    index = row_at(text, r["size"])
    cs = cells(text[index])
    check_coef(cs[1], r)
    check_se(cells(text[index+1])[1], r)
    assert abs(float(cs[2].replace(r"\%", ""))-float(r["premium"])) <= .050001
    check_p(cs[3], r)
text = lines("regression_elasticity_benchmark_table.tex")
for sample, label in [("raw", "No controls"), ("full", "Full sample"), ("formal", "Formal workers"), ("informal", "Informal workers")]:
    cs = next(cells(line) for line in text if f"Colombia (GEIH) & {label} &" in line)
    r = coefficients[f"elasticity_{sample}", "log_size_midpoint"]
    check_coef(cs[2], r)
    check_se(cs[3], r)
text = lines("regression_polynomial_size_profile_table.tex")
for sample, label in [("raw", "Raw"), ("full", "Full sample"), ("formal", "Formal workers"), ("informal", "Informal workers")]:
    index = row_at(text, label)
    cs, ses = cells(text[index]), cells(text[index+1])
    for j, term in enumerate(["log_size_midpoint", "log_size_midpoint_sq"], 1):
        r = coefficients[f"polynomial_{sample}", term]
        check_coef(cs[j], r)
        check_se(ses[j], r)
    r = next(r for r in read("polynomial_101_contrasts") if r["sample"] == sample)
    assert abs(float(re.match(r"(-?\d+\.\d+)", cs[3])[1])-float(r["premium"])) <= .050001
    assert cs[3].split(r"\%")[1] == expected_stars(r)

# Descriptive rows are checked against the current regenerated aggregates.
text = lines("descriptive_core_size_2008_2025_table.tex")
with (ROOT / "Paper/tables/descriptive_core_size_2008_2025.csv").open(encoding="utf-8-sig", newline="") as f:
    desc = {r['firm_size']: r for r in csv.DictReader(f)}
for size in SIZES+["All workers"]:
    cs = cells(text[row_at(text, size)])
    r = desc[size]
    for j, year in enumerate(["2008", "2025"]):
        assert abs(float(cs[1+j].replace(r"\%", ""))-100*float(r["employment_share_"+year])) <= .050001
        assert abs(float(cs[3+j].replace(",", ""))-float(r["mean_income_"+year])) <= .50001
        expected_ratio = float(r["mean_income_"+year]) / float(desc["101+"]["mean_income_"+year])
        assert abs(float(r["wage_ratio_"+year])-expected_ratio) < 1e-8
        assert abs(float(cs[5+j])-expected_ratio) <= .005001
    cagr = 100*((float(r["mean_income_2025"])/float(r["mean_income_2008"]))**(1/17)-1)
    assert abs(float(cs[7].replace(r"\%", ""))-cagr) <= .050001
print(f"PASS: {count} coefficient/SE/significance cells, the benchmark regression tables, and the descriptive endpoint table.")

# Check the separate 2025 fits side by side, including every reported interval and dash.
with (ROOT / "replication/employment_status_labels.csv").open() as f:
    occupations = {r["en"]: r["code"] for r in csv.DictReader(f)}
expected_2025 = {}
for filename in ("status_size_2025.csv", "four_way_2025.csv"):
    with (ROOT / "replication/time_output" / filename).open() as f:
        for r in csv.DictReader(f):
            if r["reportable"] == "True":
                key = (r["occupation"], r["size"], r.get("formal", "both"))
                expected_2025[key] = [float(r[col]) for col in ("premium", "ci_low", "ci_high")]
seen_2025 = set()
for line in lines("four_way_2025_table.tex"):
    heading = re.search(r"\\textit\{([^}]+)\}", line)
    if heading:
        occupation = occupations[heading[1]]
    entries = cells(line)
    size = entries[0].replace("--", "-")
    if size not in SIZES[:-1]:
        continue
    for group, entry in zip(("both", "1", "0"), entries[1:], strict=True):
        key = (occupation, size, group)
        if key in expected_2025:
            numbers = [float(v) for v in re.findall(r"-?\d+\.\d+", entry)]
            assert len(numbers) == 3 and all(abs(a-b) <= .050001 for a,b in zip(numbers, expected_2025[key])), key
            seen_2025.add(key)
        else:
            assert entry == "--", key
assert seen_2025 == expected_2025.keys()
print(f"PASS: {len(seen_2025)} published 2025 employment-specific gaps and their confidence limits.")
