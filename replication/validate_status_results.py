"""Independently reconstruct published contrasts and M2 income scenarios."""
import csv
import gzip
import json
from pathlib import Path
import numpy as np
from scipy.stats import t

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "replication/status_output"
SIZES = ["Solo", "2-3", "4-5", "6-10", "11-19", "20-30", "31-50", "51-100", "101+"]
PAID_STATUS_CODES = {1, 2, 3, 4, 5, 8, 9}
POOLED_MODELS = ("M0", "M1_no_formality", "M1", "M2")


def read(name):
    path=OUT/(name+".csv")
    zipped=path.with_suffix(".csv.gz")
    stream=gzip.open(zipped,"rt",encoding="utf-8-sig",newline="") if zipped.exists() else path.open(encoding="utf-8-sig",newline="")
    with stream as f:
        return list(csv.DictReader(f))


coef = read("coefficients")
cov = read("covariances")
models = {}
for name in POOLED_MODELS:
    rows = [r for r in coef if r["model"] == name]
    terms = [r["term"] for r in rows]
    idx = {term: j for j, term in enumerate(terms)}
    Vs = {}
    for cl in ("Sector-department", "Sector"):
        V = np.zeros((len(terms), len(terms)))
        for r in cov:
            if r["model"] == name and r["clustering"] == cl:
                V[idx[r["term1"]], idx[r["term2"]]] = float(r["covariance"])
        assert np.max(np.abs(V-V.T)) < 1e-9
        Vs[cl] = V
    models[name] = (np.array([float(r["coefficient"]) for r in rows]), idx, Vs)

pension_terms = {f"occ::{o}:formal" for o in PAID_STATUS_CODES}
assert set(models["M1"][1]) == set(models["M1_no_formality"][1]) | pension_terms
assert set(models["M1_no_formality"][1]).isdisjoint(pension_terms)


def profile(name, occupation, size, formal):
    b, idx, _ = models[name]
    z = np.zeros(len(b))
    if name == "M0":
        if size != "101+":
            term = "tamano_empresa::"+size
            z[idx[term]] = 1
            if formal:
                matches = [a for a in (term+":formal", "formal:"+term) if a in idx]
                assert len(matches) == 1
                z[idx[matches[0]]] = 1
    else:
        code = f"o{occupation}_g{SIZES.index(size)+1:02d}"
        term, ref = "os::", "o1_g09"
        if name == "M2":
            code += f"_f{formal}"
            term, ref = "osf::", "o1_g09_f1"
        if code != ref: z[idx[term+code]] = 1
    return z


checks = 0
errors = []
contrasts = read("contrasts")
assert {r["reference"] for r in contrasts} == {"101+"}
assert {r["size"] for r in contrasts} == set(SIZES[:-1])
assert {r["model"] for r in contrasts} == set(POOLED_MODELS)
for model in POOLED_MODELS:
    group = [r for r in contrasts if r["model"] == model]
    assert {int(r["occupation"]) for r in group} == ({0} if model == "M0" else PAID_STATUS_CODES)
    if model in ("M1_no_formality", "M1"):
        expected = {(o, size, cl) for o in PAID_STATUS_CODES for size in SIZES[:-1]
                    for cl in ("Sector-department", "Sector")}
        assert {(int(r["occupation"]), r["size"], r["clustering"]) for r in group} == expected
        assert len(group) == len(expected) and all(r["log_gap"] != "NA" for r in group)
dfs = {}
for cl in ("Sector-department", "Sector"):
    values = {int(float(r["df"])) for r in contrasts if r["model"] == "M2"
              and r["clustering"] == cl and r["df"] != "NA"}
    assert len(values) == 1
    dfs[cl] = values.pop()
for r in contrasts:
    if r["log_gap"] == "NA": continue
    name = r["model"]; o = int(r["occupation"]); f = int(r["formality"] == "Formal")
    b, _, V = models[name]
    z = profile(name,o,r["size"],f)-profile(name,o,r["reference"],f)
    est = z@b; se = np.sqrt(max(0,z@V[r["clustering"]]@z)); df=float(r["df"])
    p = 2*t.sf(abs(est/se),df); q=t.ppf(.975,df)
    values={"log_gap":est,"se":se,"p":p,"premium":100*np.expm1(est),
            "ci_low":100*np.expm1(est-q*se),"ci_high":100*np.expm1(est+q*se)}
    errors.extend(abs(v-float(r[k])) for k,v in values.items())
    checks += 1
assert max(errors) < 1e-7

between = read("between_status_tests")
assert len(between)==8*2*2
b, _, Vs = models["M2"]
for r in between:
    size,ref,f,cl=r["size"],r["reference"],int(r["formal"]),r["clustering"]
    assert ref=="101+"
    z=(profile("M2",4,size,f)-profile("M2",4,ref,f)
       -profile("M2",1,size,f)+profile("M2",1,ref,f))
    est=z@b;se=np.sqrt(z@Vs[cl]@z)
    df=dfs[cl]
    for k,v in {"log_difference":est,"se":se,"p":2*t.sf(abs(est/se),df)}.items():
        assert abs(float(r[k])-v)<1e-7

for r in read("formal_minus_informal_101_contrasts"):
    if r["log_gap"]=="NA": continue
    o,size,ref,cl=int(r["occupation"]),r["size"],r["reference"],r["clustering"]
    assert ref=="101+"
    z=(profile("M2",o,size,1)-profile("M2",o,ref,1)
       -profile("M2",o,size,0)+profile("M2",o,ref,0))
    assert abs(float(r["log_gap"])-z@b)<1e-7
    assert abs(float(r["se"])-np.sqrt(z@Vs[cl]@z))<1e-7

ep = read("endpoint_coefficients")
terms = [r["term"] for r in ep]; idx={v:k for k,v in enumerate(terms)}
b = np.array([float(r["coefficient"]) for r in ep])
Vs = {}
for r in read("endpoint_covariances"):
    V=Vs.setdefault(r["clustering"],np.zeros((len(terms),len(terms))))
    V[idx[r["term1"]],idx[r["term2"]]]=float(r["covariance"])


def endpoint(o,g,f,year):
    z=np.zeros(len(terms));code=f"y{year}_o{o}_g{SIZES.index(g)+1:02d}_f{f}"
    if code != f"y{year}_o1_g09_f1": z[idx["cell_year::"+code]]=1
    return z


endpoint_errors=[]
for r in read("endpoint_changes"):
    assert r["reference"]=="101+"
    o=int(r["occupation"]); f=int(r["formal"])
    early=endpoint(o,r["size"],f,2008)-endpoint(o,r["reference"],f,2008)
    late=endpoint(o,r["size"],f,2025)-endpoint(o,r["reference"],f,2025)
    z=late-early; est=z@b; se=np.sqrt(max(0,z@Vs[r["clustering"]]@z))
    vals={"log_gap":est,"se":se,"p":2*t.sf(abs(est/se),float(r["df"])),
          "premium_2008":100*np.expm1(early@b),"premium_2025":100*np.expm1(late@b)}
    endpoint_errors.extend(abs(v-float(r[k])) for k,v in vals.items())
assert max(endpoint_errors)<1e-7
assert max(abs(float(r["error"])) for r in read("endpoint_replication_check"))<1e-7
assert float(read("endpoint_covariance_check")[0]["raw_covariance_error"])<1e-7
assert abs(float(read("prediction_check")[0]["error"]))<1e-9

origin=read("income_origin_aggregates")
scenarios=read("income_scenarios")
b,_,_=models["M2"]
income_errors=[]
small_firm = "informal_own_to_formal_private_2_3"
for sc in ("formalize_same_size","formal_to_101","informal_to_101","all_to_101_same_formality",
           "combined_formal_101","own_account_to_private",small_firm):
    for method in ("predicted","observed"):
        denominator=0;change=0;mover_base=0;moved_workers=0;workers=0
        for r in origin:
            o=int(r["occupation"]);g=int(r["size_id"]);f=int(r["formal"])
            destg=9 if sc in ("all_to_101_same_formality","combined_formal_101") or (sc=="formal_to_101" and f==1) or (sc=="informal_to_101" and f==0) else g
            destf=1 if sc in ("combined_formal_101","formalize_same_size") else f
            desto=1 if sc=="own_account_to_private" and o==4 else o
            if sc == small_firm and (o, f) == (4, 0):
                desto, destg, destf = 1, 2, 1
            z=profile("M2",desto,SIZES[destg-1],destf)-profile("M2",o,SIZES[g-1],f)
            mass=float(r[method+"_income"]);w=float(r["workers"])
            change+=mass*np.expm1(z@b);denominator+=mass;workers+=w
            if (o,g,f)!=(desto,destg,destf):mover_base+=mass;moved_workers+=w
        target=[r for r in scenarios if r["scenario"]==sc and r["support"]=="unrestricted" and r["method"]==method][0]
        for k,v in {"gain_pct":100*change/denominator,"mover_gain_pct":100*change/mover_base,
                    "moved_workers":moved_workers,"workers":workers}.items():
            income_errors.append(abs(v-float(target[k])))
assert max(income_errors)<1e-6

# Published assignments and their occupational breakdown must use the same movers.
support = {r["scenario"]: r for r in read("income_support")}
breakdown = read("income_by_status")
assert support[small_firm]["reported_support"] == "unrestricted"
for sc, diagnostic in support.items():
    rule = diagnostic["reported_support"]
    reported = next(r for r in scenarios if r["scenario"] == sc and r["support"] == rule and r["method"] == "predicted")
    by_status = [r for r in breakdown if r["scenario"] == sc]
    for part, total in (("contribution_pp", "gain_pct"), ("moved_workers", "moved_workers"), ("workers", "workers")):
        np.testing.assert_allclose(sum(float(r[part]) for r in by_status), float(reported[total]), rtol=1e-12)
    if sc == small_firm:
        intended = float(diagnostic["intended_workers"])
        np.testing.assert_allclose(float(reported["moved_workers"]), intended)
        local = next(r for r in scenarios if r["scenario"] == sc and r["support"] == "both_present_2025" and r["method"] == "predicted")
        eligible_share = float(local["moved_workers"]) / intended
        np.testing.assert_allclose(100 * (1 - eligible_share), float(diagnostic["absent_2025_pct"]))
        np.testing.assert_allclose(float(local["workers"]), float(reported["workers"]))

# Rebuild the cross-status level differences and their joint uncertainty without the R scenario code.
b, _, covariance = models["M2"]
V = covariance["Sector-department"]
df_m2 = {int(float(r["df"])) for r in contrasts if r["model"] == "M2" and
         r["clustering"] == "Sector-department" and r["df"] != "NA"}
assert len(df_m2) == 1
critical = t.ppf(.975, df_m2.pop())
origins = {(int(r["occupation"]), int(r["size_id"]), int(r["formal"])): r for r in origin}
pairs = read("own_account_private_cells")
assert {(int(r["size_id"]), int(r["formal"])) for r in pairs} == {(g,f) for g in range(1,10) for f in (0,1)}
groups = {"workforce": origin, "own_account": [r for r in origin if r["occupation"] == "4"]}
for f, name in ((0,"informal_own_account"),(1,"formal_own_account")):
    groups[name] = [r for r in groups["own_account"] if int(r["formal"]) == f]
gradients = {name: np.zeros_like(b) for name in groups}
increments = {name: 0.0 for name in groups}
for pair in pairs:
    g, f = int(pair["size_id"]), int(pair["formal"])
    own = origins[4, g, f]
    assert int(own["n"]) == int(pair["n_own_2025"])
    assert int(origins[1, g, f]["n"]) == int(pair["n_private_2025"])
    z = profile("M2",1,SIZES[g-1],f) - profile("M2",4,SIZES[g-1],f)
    delta = z @ b
    width = critical * np.sqrt(z @ V @ z)
    np.testing.assert_allclose([float(pair[k]) for k in ("gap_pct","ci_low","ci_high")],
                               100*np.expm1([delta, delta-width, delta+width]), atol=1e-9)
    mass = float(own["predicted_income"])
    for name in ("workforce","own_account","formal_own_account" if f else "informal_own_account"):
        gradients[name] += mass * np.exp(delta) * z
        increments[name] += mass * np.expm1(delta)

def check_occupational_summary(scenario_name, rows, populations, changes, slopes):
    rules = {"unrestricted", "pooled_n30", "target_n30", "both_present_2025", "both_pooled_n30", "both_2025_n30"}
    expected = {(rule, name) for rule in rules for name in populations}
    assert len(rows) == len(expected) and {(r["support"], r["group"]) for r in rows} == expected
    for row in rows:
        name = row["group"]
        denom = sum(float(r["predicted_income"]) for r in populations[name])
        np.testing.assert_allclose(float(row["baseline_income"]), denom, rtol=1e-12)
        if row["support"] == "unrestricted":
            change = 100 * changes[name] / denom
            width = 100 * critical * np.sqrt(slopes[name] @ V @ slopes[name]) / denom
            np.testing.assert_allclose([float(row[k]) for k in ("gain_pct","ci_low","ci_high")],
                                       [change, change-width, change+width], atol=1e-9)
        if name == "workforce":
            scenario = next(r for r in scenarios if r["scenario"] == scenario_name
                            and r["method"] == "predicted" and r["support"] == row["support"])
            for key in ("gain_pct","workers","moved_workers"):
                np.testing.assert_allclose(float(row[key]), float(scenario[key]), rtol=1e-12, atol=1e-10)


check_occupational_summary("own_account_to_private", read("own_account_private_scenarios"),
                           groups, increments, gradients)

# The same income increment enters each population's numerator. The denominator differs.
small_grad = np.zeros_like(b)
small_increment = 0.0
source = groups["informal_own_account"]
dest = profile("M2", 1, "2-3", 1)
for row in source:
    z = dest - profile("M2", 4, SIZES[int(row["size_id"])-1], 0)
    mass = float(row["predicted_income"])
    small_increment += mass * np.expm1(z @ b)
    small_grad += mass * np.exp(z @ b) * z
small_groups = {"workforce": origin, "informal_own_account": source}
check_occupational_summary(small_firm, read(small_firm), small_groups,
                           dict.fromkeys(small_groups, small_increment), dict.fromkeys(small_groups, small_grad))
stats=read("model_statistics")
cells = read("cells_pooled")
sample_n = sum(int(r["n"]) for r in cells)
nonempty = sum(int(r["n"]) > 0 for r in cells)
assert sample_n == 5426172 and {int(r["n"]) for r in stats} == {sample_n}
expected = {(o,g,f) for o in PAID_STATUS_CODES for g in range(1,len(SIZES)+1) for f in (0,1)}
observed = {(int(r["occupation"]),int(r["size_id"]),int(r["formal"])) for r in cells}
assert len(cells) == nonempty == len(expected) and observed == expected
assert {int(r["occupation"]) for r in read("status_totals")} == PAID_STATUS_CODES
annual_cells = read("cells_by_year")
assert {r["anio"] for r in annual_cells} == {str(y) for y in range(2008,2026) if y!=2020}
for source in (annual_cells, read("status_size_cells"), origin, breakdown,
               read("formal_minus_informal_101_contrasts"), read("annual_profiles"), read("endpoint_changes")):
    assert {int(r["occupation"]) for r in source} == PAID_STATUS_CODES
result={"status":"PASS","pooled_contrasts_checked":checks,"pooled_max_error":max(errors),
        "endpoint_max_error":max(endpoint_errors),"income_max_error":max(income_errors),
        "occupational_cell_contrasts":len(pairs),"occupational_unrestricted_intervals":len(groups),
        "small_firm_unrestricted_intervals":len(small_groups),
        "reported_scenario_breakdowns":len(support),
        "N":sample_n,"paid_status_codes":sorted(PAID_STATUS_CODES),"nonempty_cells":nonempty,
        "scope":"Checks of exported pooled and joint regressions and income assignments against fitted coefficients, covariance matrices and population aggregates."}
(OUT/"validation.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
print(json.dumps(result,indent=2))
