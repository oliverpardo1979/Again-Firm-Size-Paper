"""Independent arithmetic and consistency checks on the published regression outputs."""
import csv
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "replication/regression_output"
local_dependencies = ROOT / "build/qa_dependencies"
if local_dependencies.is_dir():
    sys.path.insert(0, str(local_dependencies))
from scipy.stats import t


def read(name):
    with (OUT / f"{name}.csv").open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


contrasts = read("contrasts")
lookup = {(r["model"], r["reference"], r["size"], r["parameter"]): r for r in contrasts}
for name in ["contrasts", "coefficients", "annual_profiles", "formal_informal_gaps", "formal_101_contrasts", "polynomial_101_contrasts"]:
    for row in read(name):
        b, se, df, p = [float(row[k]) for k in ["estimate", "std.error", "df", "p.value"]]
        assert se > 0 and df > 0
        assert abs(float(row["premium"]) - 100*math.expm1(b)) < 1e-8
        assert abs(p - 2*t.sf(abs(b/se), df)) < 1e-10
        for side, sign in [("low", -1), ("high", 1)]:
            log_bound = b + sign*t.ppf(.975, df)*se
            assert abs(float(row[f"conf.{side}"]) - log_bound) < 1e-8
            assert abs(float(row[f"ci_{side}"]) - 100*math.expm1(log_bound)) < 1e-6

for row in contrasts:
    model, ref, size, param = [row[k] for k in ["model", "reference", "size", "parameter"]]
    base = lambda s: 0.0 if s == "Solo" else float(lookup[model, "Solo", s, param]["estimate"])
    assert abs(float(row["estimate"]) - (base(size)-base(ref))) < 1e-10
    reverse = lookup.get((model, size, ref, param))
    if reverse:
        assert abs(float(row["estimate"]) + float(reverse["estimate"])) < 1e-10
        assert abs(float(row["std.error"]) - float(reverse["std.error"])) < 1e-10
        assert abs(float(row["p.value"]) - float(reverse["p.value"])) < 1e-10

for size in ["2-3", "4-5", "6-10", "11-19", "20-30", "31-50", "51-100", "101+"]:
    for param in ["informal", "interaction", "formal"]:
        a = lookup["simple", "Solo", size, param]
        b = lookup["geo_interacted1", "Solo", size, param]
        assert abs(float(a["estimate"])-float(b["estimate"])) < 1e-10

equivalent_models = {"common1": "geo_raw", "common4": "geo_common1"}
for row in contrasts:
    if row["model"] in equivalent_models:
        other = lookup[equivalent_models[row["model"]], row["reference"], row["size"], "common"]
        for field in ("estimate", "std.error", "p.value", "conf.low", "conf.high"):
            assert abs(float(row[field]) - float(other[field])) < 1e-10, (row["model"], row["size"], field)

for row in read("reference_invariance_check"):
    assert max(abs(float(row[k])) for k in ["coef_error", "se_error"]) < 1e-7
for row in read("dynamic_fit_check"):
    assert int(row["n"]) == 634042
    assert max(abs(float(row[k])) for k in ["coefficient_error", "covariance_error", "r2_error"]) < 1e-7
for row in read("preferred_replication_check"):
    assert max(abs(float(v)) for k, v in row.items() if k.endswith("error")) < 1e-7

models = {r["model"]: r for r in read("models")}
assert all("ref = '101+'" in models[m]["formula"] for m in ["common1", "simple", "geo_interacted4", "trend"])
assert "ref2 = '101+'" in models["dynamic"]["formula"]
assert all(r["reference"] == "101+" and r["size"] != "101+" for r in read("annual_profiles"))
assert models["simple"]["sample_hash"] == models["geo_interacted1"]["sample_hash"]
for name in ("common1", "common2", "common3", "common4", "geo_raw", "geo_worker", "geo_worker_formality"):
    assert models[name]["sample_hash"] == models["common1"]["sample_hash"]
    assert models[name]["cluster"] == "~sector_depto" and int(models[name]["df"]) == 560
for name in ("geo_raw", "geo_worker", "geo_worker_formality"):
    assert "|" not in models[name]["formula"]
assert models["geo_raw"]["formula"] == models["common1"]["formula"]
assert models["geo_worker"]["formula"] == models["common3"]["formula"].split(" | ")[0]
assert models["geo_worker_formality"]["formula"] == models["geo_worker"]["formula"] + " + formal"
assert int(models["common1"]["n"]) == int(models["simple"]["n"]) == 5426314
assert int(models["geo_interacted4"]["n"]) == 5426172
assert int(models["simple"]["df"]) == 16
assert int(models["geo_interacted4"]["df"]) == 558
with (ROOT / "replication/output/preferred_coefficients.csv").open(encoding="utf-8-sig", newline="") as f:
    cached_preferred = list(csv.DictReader(f))
new_preferred = {r["term"]: r for r in read("coefficients") if r["model"] == "geo_interacted4"}
assert set(new_preferred) == {r["term"] for r in cached_preferred}
for row in cached_preferred:
    new = new_preferred[row["term"]]
    assert abs(float(row["estimate"])-float(new["estimate"])) < 1e-7
    assert abs(float(row["se"])-float(new["std.error"])) < 1e-7
print(f"PASS: {len(models)} models, {len(contrasts)} contrasts, t-based inference, percentage transformations,")
print("reference invariance, identical point estimates across clustering conventions, and preferred-model replication.")
print("Preferred coefficients and standard errors agree across the regression and income-scenario pipelines.")
