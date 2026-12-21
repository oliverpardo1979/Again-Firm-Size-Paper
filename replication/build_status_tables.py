"""Typeset results by status in employment and the M0 benchmark from versioned aggregates."""
import csv
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "replication/status_output"
SEC = ROOT / "Paper/sections"
SIZES = ["Solo", "2-3", "4-5", "6-10", "11-19", "20-30", "31-50", "51-100", "101+"]


def read(name, directory=OUT):
    with (directory / (name + ".csv")).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def one(rows, **keys):
    found = [r for r in rows if all(r[k] == str(v) for k, v in keys.items())]
    assert len(found) == 1, keys
    return found[0]


def num(x, digits=1):
    return "--" if x in (None, "NA", "") else f"{float(x):.{digits}f}"


def pv(r):
    p = float(r["p"])
    return "$<0.001$" if p < .001 else f"{p:.3f}"


def line(vals):
    return " & ".join(vals) + r" \\"


def table(file, caption, label, spec, header, rows, notes, placement="htbp"):
    text = [rf"\begin{{table}}[{placement}]", r"\centering\small", "\\caption{"+caption+"}",
            "\\label{"+label+"}", "\\begin{tabular}{"+spec+"}", r"\toprule", line(header),
            r"\midrule", *rows, r"\bottomrule", r"\end{tabular}", r"\par\vspace{0.3em}",
            r"\begin{minipage}{0.97\textwidth}\footnotesize", "Notes: "+notes,
            r"\end{minipage}", r"\end{table}", ""]
    (SEC / (file+".tex")).write_text("\n".join(text), encoding="utf-8")


C = read("contrasts")
cells = read("cells_pooled")
NAMES = {int(r["code"]): r["en"] for r in read("employment_status_labels", ROOT / "replication")}
assert set(NAMES) == {int(r["occupation"]) for r in cells}
sample_n = sum(int(r["n"]) for r in cells)
assert {int(r["n"]) for r in read("model_statistics")} == {sample_n}


def contrast(o, ref, size, model="M2", f="Formal", cl="Sector-department"):
    return one(C, model=model, occupation=o, reference=ref, size=size,
               formality=f, clustering=cl)


def reportable(r):
    return (r["premium"] != "NA" and min(float(r["n_origin"]), float(r["n_destination"])) >= 30
            and min(float(r["clusters_origin"]), float(r["clusters_destination"])) >= 10
            and not (r["size"] == "Solo" and r["occupation"] in ("2", "5")))


def entry(r):
    if not reportable(r):
        return "--"
    star = "***" if float(r["p"]) < .01 else "**" if float(r["p"]) < .05 else "*" if float(r["p"]) < .1 else ""
    return num(r["premium"])+star


profile_columns = (
    ("No formality control", "M1_no_formality", "Common within status"),
    ("M1", "M1", "Common within status"),
    ("M2 formal", "M2", "Formal"),
    ("M2 informal", "M2", "Informal"),
)
profile_headers = [heading for heading, _, _ in profile_columns]


def profile_values(occupation, reference, size):
    return [entry(contrast(occupation, reference, size, model, group)) for _, model, group in profile_columns]


notes = (r"Percentage gaps compare workers with the same status in employment across firm sizes, using 101+ as the reference. "
         r"The first column pools formal and informal workers in Equation~(\ref{eq:status-size-no-formality}). M1 adds a category-specific pension contribution control "
         r"as in Equation~(\ref{eq:status-size}). M2 estimates separate gaps by formality in Equation~(\ref{eq:status-size-formality}). "
         f"All use {sample_n:,} observations, GEIH expansion weights, worker controls, and activity--region--year fixed effects. "
         r"Stars use two-sided tests of log gaps with standard errors clustered by economic activity--region (559 clusters, 558 degrees of freedom). "
         r"Dashes suppress contrasts with fewer than 30 observations or 10 activity--region clusters at either endpoint, "
         r"and solo comparisons for government employees and employers. "
         r"* $p<0.10$, ** $p<0.05$, *** $p<0.01$.")
rows = []
ref = "101+"
for size in ("Solo", "11-19"):
    if rows: rows.append(r"\midrule")
    rows.append(r"\multicolumn{5}{l}{\textit{" + size.replace("-", "--") + r" relative to 101+}} \\")
    for o in NAMES:
        rows.append(line([NAMES[o], *profile_values(o, ref, size)]))
table("status_premiums_table", "Hourly income relative to 101+ by status in employment (\\%)", "tab:status-premiums",
      "lrrrr", ["Status in employment", *profile_headers], rows, notes, placement="!ht")

rows=[]
for o in NAMES:
    total=sum(int(r["n"]) for r in cells if r["occupation"]==str(o))
    vals=[str(int(one(cells,occupation=o,size=g,formal=f)["n"])) for g,f in (("Solo",1),("Solo",0),("101+",1),("101+",0))]
    rows.append(line([NAMES[o],f"{total:,}",*vals]))
table("status_cells_table","Observations by status in employment and endpoint cell","tab:status-cells",
      "p{0.31\\textwidth}rrrrr",["Status in employment","Total",r"\shortstack{Solo\\formal}",r"\shortstack{Solo\\informal}",r"\shortstack{101+\\formal}",r"\shortstack{101+\\informal}"],rows,
      r"Counts pool estimation observations over 2008--2019 and 2021--2025. "
      r"The total covers all nine sizes. Estimating an earnings gap requires observations in both comparison cells. "
      r"Solo observations for government employees and employers enter estimation. Their solo contrasts are omitted from the size profiles.")

def write_profiles():
    content=[r"\begingroup\small",r"\begin{longtable}{lrrrr}",
      r"\caption{Hourly income gaps relative to 101+ by firm size and status in employment (\%)}\label{tab:status-profiles-101}\\",
      r"\toprule",line(["Firm size", *profile_headers]),r"\midrule\endfirsthead",
      r"\toprule",line(["Firm size", *profile_headers]),r"\midrule\endhead",
      r"\bottomrule\endfoot"]
    for o in NAMES:
        content.append(r"\multicolumn{5}{l}{\textit{"+NAMES[o]+r"}}\\*")
        group_rows = []
        for size in SIZES:
            if size==ref: continue
            group_rows.append([size, *profile_values(o, ref, size)])
        if all(all(v=="--" for v in row[1:]) for row in group_rows):
            content.append(r"\multicolumn{5}{l}{Insufficient observations or clusters in the 101+ group.}\\")
        else:
            content.extend(line(row)+(r"*" if j<len(group_rows)-1 else "") for j,row in enumerate(group_rows))
        content.append(r"\addlinespace")
    content.extend([r"\end{longtable}",r"\noindent\footnotesize Notes: "+notes,r"\endgroup",""])
    (SEC/"status_profiles_101_table.tex").write_text("\n".join(content),encoding="utf-8")


write_profiles()

rows=[]
for o,size in ((1,"Solo"),(4,"Solo"),(1,"11-19"),(4,"11-19"),(2,"11-19"),(5,"11-19"),(8,"Solo")):
    for f in ("Formal","Informal"):
        r=contrast(o,ref,size,f=f); s=contrast(o,ref,size,f=f,cl="Sector")
        if reportable(r): rows.append(line([NAMES[o],size,f,num(r["premium"]),pv(r),pv(s)]))
table("status_clustering_table","M2 income gaps relative to 101+ under alternative clustering","tab:status-clustering",
      "l ll rrr",["Status","Firm size","Formality",r"Gap (\%)","$p$ (AR)","$p$ (Act.)"],rows,
      r"AR denotes activity--region clustering and Act. denotes clustering by economic activity. Coefficients and samples do not change. "
      r"Day laborers are concentrated in agriculture. Their size groups span few economic activities, limiting the informativeness of activity-clustered inference.")

S=read("income_scenarios"); P=read("income_population")[0]
support_by_scenario = {r["scenario"]: r for r in read("income_support")}
SMALL_FIRM = "informal_own_to_formal_private_2_3"
SC={"formalize_same_size":"Informal to formal, same size","formal_to_101":"Formal to formal 101+",
    "informal_to_101":"Informal to informal 101+",
    "all_to_101_same_formality":"All workers to 101+, same formality",
    "combined_formal_101":"All workers to formal 101+",
    SMALL_FIRM:r"Informal own-account to formal private employee, 2--3 workers"}

reported_rows = [(sc, label, support_by_scenario[sc]["reported_support"]) for sc, label in SC.items()]
reported_rows.append((SMALL_FIRM, r"\quad\textit{Local destination observed}", "both_present_2025"))

joint = "combined_formal_101"
m0_output = ROOT / "replication/output"
m0_joint = [r for r in read("scenario_results", m0_output)
            if r["scenario"] == joint and r["metric"] == "weekly"
            and r["support"] == support_by_scenario[joint]["reported_support"]]
m0_all = one(m0_joint, method="predicted_common_smear", population="all")
m0_movers = one(m0_joint, method="predicted_common_smear", population="movers")
m0_observed = one(m0_joint, method="observed_residual_preserved", population="all")
m0_workers = sum(float(r["sum_w"]) for r in read("baseline_groups_2025", m0_output))
m0_moved = m0_workers * float(m0_all["moved_worker_share_pct"]) / 100
if not math.isclose(m0_workers, float(P["workers"]), rel_tol=1e-10):
    raise ValueError("M0 and M2 use different weighted 2025 populations")

income_rows = []
sensitivity_rows = []
for sc, label, rule in reported_rows:
    p = one(S, scenario=sc, support=rule, method="predicted")
    o = one(S, scenario=sc, support=rule, method="observed")
    if sc == joint:
        if not math.isclose(m0_moved, float(p["moved_workers"]), rel_tol=1e-10):
            raise ValueError("M0 and M2 reassign different numbers of workers")
        label += " (M2)"
    if sc == "all_to_101_same_formality":
        income_rows.append(r"\midrule")
        sensitivity_rows.append(r"\midrule")
    income_rows.append(line([label, num(float(p["moved_workers"]) / 1e6, 2),
                             num(p["mover_gain_pct"]), num(p["gain_pct"])]))
    sensitivity_rows.append(line([label, num(p["gain_pct"]), num(o["gain_pct"])]))
    if sc == joint:
        benchmark = r"\quad\textit{Same assignment (M0)}"
        income_rows.append(line([benchmark, num(m0_moved / 1e6, 2),
                                 num(m0_movers["gain_pct"]), num(m0_all["gain_pct"])]))
        sensitivity_rows.append(line([benchmark, num(m0_all["gain_pct"]), num(m0_observed["gain_pct"])]))

occupation_intervals = []
for rule in ("unrestricted", "both_present_2025"):
    row = one(read("informal_own_to_formal_private_2_3"), support=rule, group="workforce")
    occupation_intervals.append(f'[{num(row["ci_low"], 2)}, {num(row["ci_high"], 2)}]')
table("income_counterfactuals_2025_table","Illustrative changes in weekly labor income, 2025","tab:income-counterfactuals-2025",
      "p{0.38\\textwidth}rrr",["Assignment",r"\shortstack{Reassigned\\workers\\(millions)}",r"\shortstack{Reassigned workers\\Mean income\\change (\%)}",r"\shortstack{All workers\\Mean income\\change (\%)}"],income_rows,
      f'The 2025 sample represents {float(P["workers"])/1e6:.2f} million workers. '
      r"Equation~(\ref{eq:income-counterfactual}) uses pooled M2 estimates except in the row labeled M0. "
      r"Workers retain their status in employment in all assignments to 101+. Hours and survey weights are fixed throughout. "
      r"The last row requires a formal private employee in a firm of 2--3 in the same activity and region in 2025. "
      "For the last two all-worker gains, 95 percent delta-method intervals are "
      + " and ".join(occupation_intervals)
      + " percent. They use the M2 covariance clustered by activity--region, conditional on baseline earnings, hours, weights and assignments.")
table("income_counterfactual_sensitivity_table","Changes in weekly labor income under alternative baselines","tab:income-counterfactual-sensitivity",
      r"p{0.46\textwidth}rr",["Assignment","Predicted baseline", "Observed baseline"],sensitivity_rows,
      r"Percentage changes in mean weekly labor income across all workers. Both columns apply the same model's destination-to-origin earnings ratios. "
      r"The first weights those ratios by fitted baseline earnings and the second by observed earnings. Both use GEIH expansion weights. "
      r"All rows use M2 except the row labeled M0. The last row requires a destination employee in the same economic activity and region in 2025.")
rows=[]
for sc,label in SC.items():
    if sc == SMALL_FIRM:
        continue
    r=support_by_scenario[sc]
    gains = [num(one(S, scenario=sc, support=rule, method="predicted")["gain_pct"])
             for rule in ("unrestricted", "pooled_n30", "target_n30")]
    rows.append(line([label,num(r["absent_2025_pct"]),*gains]))
table("income_counterfactual_support_table","Destination-cell support for size and formalization assignments","tab:income-counterfactual-support",
      "p{0.36\\textwidth}rrrr",["Assignment",r"\shortstack{No destination\\in 2025 (\%)}",r"\shortstack{Unrestricted\\gain (\%)}",r"\shortstack{Pooled\\$n\geq30$\\gain (\%)}",r"\shortstack{2025\\$n\geq30$\\gain (\%)}"],rows,
      r"Destination cells combine economic activity, region, status in employment, firm size, and formality. "
      r"The first column is the percentage of the target group with no observed destination in 2025, before any restriction. "
      r"The remaining columns are changes in total predicted weekly income across all workers. "
      r"Workers stay at origin if the local count falls below the minimum. Table~\ref{tab:income-counterfactuals-2025} reports the local check for the move from own-account work to private employment.")

pairs = read("own_account_private_cells")
rows = []
for size in SIZES:
    values = [size.replace("-", "--")]
    for formal in (1, 0):
        p = one(pairs, size=size, formal=formal)
        values.append(rf'\({num(p["gap_pct"])}\;[{num(p["ci_low"])},{num(p["ci_high"])}]\)')
        values.append(f'{int(p["n_private_2025"]):,} / {int(p["n_own_2025"]):,}')
    rows.append(line(values))
table("own_account_private_table", "Hourly earnings of private-sector employees relative to own-account workers",
      "tab:own-account-private", "lrrrr",
      ["Firm size", r"\shortstack{Formal\\Gap (\%)}", r"\shortstack{Formal\\2025 counts}",
       r"\shortstack{Informal\\Gap (\%)}", r"\shortstack{Informal\\2025 counts}"], rows,
      r"Each estimate compares a private-sector employee with an own-account worker in the same firm-size and pension-contribution category. "
      r"Estimates use pooled M2 coefficients for 2008--2019 and 2021--2025. Brackets give 95 percent intervals clustered by activity--region. "
      r"The counts give the numbers of private-sector employees and own-account workers observed in 2025, in that order.", placement="!htbp")

rows=[]
for r in read("income_by_status"):
    if r["scenario"]=="combined_formal_101":
        rows.append(line([NAMES[int(r["occupation"] )],f'{float(r["workers"])/1e6:.2f}',num(r["gain_pct"]),num(r["contribution_pp"])]))
table("status_income_contributions_table","Contributions to the joint M2 income gain by status in employment","tab:status-income-contributions",
      "lrrr",["Status in employment", "Workers (millions)",r"\shortstack{Group income\\change (\%)}",r"\shortstack{Contribution to\\total change (pp)}"],rows,
      r"All workers are assigned to formal 101+ within their original status in employment. Group changes include workers not reassigned. "
      r"Contributions use each group's baseline predicted income share and sum to the change across all workers.")

if (OUT/"endpoint_changes.csv").exists():
    E=read("endpoint_changes")
    annual=read("annual_profiles")
    rows=[]
    for size in ("Solo","11-19"):
        if rows: rows.append(r"\midrule")
        rows.append(r"\multicolumn{6}{l}{\textit{"+size.replace("-","--")+r" relative to 101+}}\\")
        for o in (1,4):
            for f in (1,0):
                r=one(E,occupation=o,formal=f,reference=ref,size=size,clustering="Sector-department")
                thin = any(not reportable(one(annual,year=year,occupation=o,formal=f,
                                               reference=ref,size=size)) for year in (2008,2025))
                vals=(["--"]*4 if thin else [num(r["premium_2008"]),num(r["premium_2025"]),
                  f'{float(r["premium_2025"])-float(r["premium_2008"]):.1f}',pv(r)])
                rows.append(line([NAMES[o],"Formal" if f else "Informal",*vals]))
    table("status_endpoint_table","M2 income gaps relative to 101+ in 2008 and 2025","tab:status-endpoints",
          "llrrrr",["Status","Formality",r"2008 (\%)",r"2025 (\%)","Change (pp)","$p$-value"],rows,
          r"Equation~(\ref{eq:preferred-dynamics}). Changes in percentage points are computed before rounding. "
          r"Two-sided tests compare endpoint log-wage contrasts using joint estimation and activity--region clustering. "
          r"A reported gap requires at least 30 observations and 10 activity--region clusters in both size groups in both years. "
          r"Only eight formal private-sector employees reported solo work in 2008.")
    rows=[]
    for o,size in ((1,"Solo"),(1,"11-19"),(4,"Solo"),(4,"11-19"),(2,"11-19"),(5,"11-19"),(8,"Solo")):
        for f in (1,0):
            matches=[r for r in E if r["occupation"]==str(o) and r["formal"]==str(f) and r["reference"]==ref and r["size"]==size]
            values=["--"]*6
            if matches:
                r=one(matches,clustering="Sector-department")
                endpoints=[one(annual,year=yr,occupation=o,formal=f,reference=ref,size=size) for yr in (2008,2025)]
                if all(reportable(a) for a in endpoints):
                    values=[num(r["premium_2008"]),num(r["premium_2025"]),
                            *[pv(one(matches,clustering=cl)) for cl in ("Sector-department","Sector","Department","Sector and department")]]
            rows.append(line([NAMES[o],size,"F" if f else "I",*values]))
    table("status_endpoint_clustering_table","M2 endpoint tests by status in employment and clustering","tab:status-endpoint-clustering",
          ">{\\raggedright\\arraybackslash}p{0.24\\textwidth}llrrrrrr",["Status","Size","F/I", "2008", "2025", "$p$ AR", "$p$ Act.", "$p$ Reg.", "$p$ A+R"],rows,
          r"Hourly income gaps compare the indicated size with 101+ within each status and formality group. F denotes formal and I informal. "
          r"All $p$-values test equality of endpoint log-wage contrasts. AR, Act., Reg., and A+R denote activity--region, economic activity, region, "
          r"and two-way economic activity and region clustering. These are pointwise tests. Dashes mark comparisons with fewer than 30 observations or 10 activity--region clusters "
          r"in any reference or destination cell in either year. Formal private employees have only eight solo observations in 2008. "
          r"In 2025, 101+ includes only 9 formal and 3 informal employers, "
          r"7 informal government employees, and 15 informal day laborers. Formal day laborers have only 16 solo observations in 2008 and 17 in 2025. "
          r"All estimates and cell counts remain available in the replication files.")
print("Tables by status in employment generated from aggregate CSV files.")
