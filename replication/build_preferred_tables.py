"""Generate the preferred-model extension tables from aggregate, inspectable outputs."""
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "replication/preferred_output"
SECTIONS = ROOT / "Paper/sections"


def read(name):
    with (OUT / f"{name}.csv").open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def select(rows, **keys):
    result = [r for r in rows if all(r[k] == v for k, v in keys.items())]
    assert len(result) == 1, keys
    return result[0]


def pvalue(row):
    p = float(row["p.value"])
    if .0495 <= p <= .0505:
        return f"{p:.4f}"
    return "$<0.001$" if p < .001 else f"{p:.3f}"


def stars(row):
    p = float(row["p.value"])
    return "***" if p < .01 else "**" if p < .05 else "*" if p < .10 else ""


def line(values):
    return "    " + " & ".join(values) + r" \\"


def table(filename, caption, label, spec, header, rows, notes, size="small"):
    text = "\n".join([
        r"\begin{table}[htbp]", r"  \centering", "  \\caption{" + caption + "}",
        "  \\label{" + label + "}", "  \\" + size, "  \\begin{tabular}{" + spec + "}",
        r"    \toprule", line(header), r"    \midrule", *rows, r"    \bottomrule",
        r"  \end{tabular}", r"  \vspace{0.3em}", r"  \begin{minipage}{0.95\textwidth}",
        r"  \footnotesize", "  Notes: " + notes, r"  \end{minipage}", r"\end{table}", ""])
    (SECTIONS / filename).write_text(text, encoding="utf-8", newline="\n")


gaps = read("formal_informal_gaps")
table("regression_preferred_formality_gap_table.tex", "Formal-informal wage gaps in the M0 benchmark",
      "tab:preferred-formality-gap", "lccc", ["Firm size", "Log-wage gap", "Premium", "$p$-value"],
      [line([r["size"], f'{float(r["estimate"]):.3f}{stars(r)}', f'{float(r["premium"]):.1f}\\%', pvalue(r)]) for r in gaps],
      r"Formal-minus-informal contrasts from Equation~(\ref{eq:main}) at each firm size. Percentage premiums use informal "
      r"workers as the denominator. Two-sided tests of the log contrasts use standard errors clustered by economic activity--region (559 clusters, 558 degrees of freedom). * "
      r"$p<0.10$, ** $p<0.05$, *** $p<0.01$.")

changes = read("endpoint_changes")
rows = []
for group in ("Formal", "Informal"):
    if rows:
        rows.append(r"    \midrule")
    rows.append(r"    \multicolumn{5}{l}{\textit{" + group + r" workers}} \\")
    for r in changes:
        if r["group"] == group:
            early, late = float(r["premium_2008"]), float(r["premium_2025"])
            rows.append(line([r["size"], f"{early:.1f}", f"{late:.1f}", f"{late-early:.1f}", pvalue(r)]))
table("regression_preferred_endpoint_changes_table.tex", "Changes in within-formality firm-size premiums, 2008--2025",
      "tab:preferred-endpoint-changes", "lrrrr", ["Firm size", "2008 (\\%)", "2025 (\\%)", "Change (pp)", "$p$-value"], rows,
      r"Estimates from Equation~(\ref{eq:benchmark-dynamics}), relative to workers in 101+ firms within each formality-year group. "
      r"Changes are in percentage points and calculated before rounding. Two-sided $p$-values test equality of the endpoint "
      r"log-wage contrasts using joint estimation and activity--region clustering. Tests are pointwise, not adjusted for multiple comparisons.")

elasticities = read("elasticities")
rows = [line(["Diegmann et al. (2026)", "No worker controls", "0.062", "n.a."]),
        line(["Diegmann et al. (2026)", "Observable worker controls", "0.036", "n.a."]), r"    \midrule"]
for sample, label in [("raw", "No controls"), ("common", "Common-slope model"), ("Formal", "Formal workers"), ("Informal", "Informal workers")]:
    r = select(elasticities, sample=sample)
    rows.append(line(["Colombia (GEIH)", label, f'{float(r["estimate"]):.3f}{stars(r)}', f'({float(r["std.error"]):.3f})']))
table("regression_preferred_elasticity_table.tex", "Approximate firm-size elasticities with M0 controls",
      "tab:preferred-elasticities", "p{0.29\\textwidth}p{0.37\\textwidth}cc", ["Source", "Specification", "Elasticity", "S.E."], rows,
      r"Literature means are from Table 1 of \citet{DiegmannMullerSchoefer2026}. All Colombian estimates use the common estimation sample. "
      r"Formal and informal slopes come from one regression, Equation~(\ref{eq:preferred-elasticity}). The common-slope row imposes "
      r"$\kappa=0$. Colombian standard errors use economic activity--region clusters (559 clusters). The formal slope uses the covariance of both slope coefficients. "
      r"* $p<0.10$, ** $p<0.05$, *** $p<0.01$.")

sensitivity = read("clustering_sensitivity")
preferred_n = int(select(read("models"), model="preferred")["n"])
rows = []
for group in ("Formal", "Informal"):
    if rows:
        rows.append(r"    \midrule")
    rows.append(r"    \multicolumn{6}{l}{\textit{" + group + r" workers}} \\")
    for model, label in [("sector_year", "Activity--year FE"), ("sector_dept_year", "Activity--region--year FE"), ("preferred", "+ Status in employment")]:
        sd = select(sensitivity, model=model, group=group, clustering="Sector-department")
        s = select(sensitivity, model=model, group=group, clustering="Sector")
        assert abs(float(sd["estimate"])-float(s["estimate"])) < 1e-12
        rows.append(line([label, f'{float(sd["premium"]):.1f}', f'{float(sd["std.error"]):.3f}', pvalue(sd), f'{float(s["std.error"]):.3f}', pvalue(s)]))
table("regression_preferred_clustering_table.tex", "Solo work relative to 101+ firms under alternative controls and clustering",
      "tab:preferred-clustering-sensitivity", "lrrrrr",
      ["Controls", "Gap (\\%)", "S.E. (AR)", "$p$ (AR)", "S.E. (Act.)", "$p$ (Act.)"], rows,
      r"Specifications from columns (1), (3), and (4) of Table~\ref{tab:firm-size-local-geography-formality-robustness}, "
      f"estimated on the same {preferred_n:,} observations. The reference is workers in 101+ firms within each formality group. AR denotes "
      r"activity--region clustering and Act. denotes clustering by economic activity. Standard errors are in log points. Two-sided tests "
      r"use 558 and 16 degrees of freedom, respectively.", size="scriptsize")
rows = []
extension_sensitivity = read("extension_clustering_sensitivity")
for exercise, title in [("Endpoint change, solo/101+", "Change in the solo/101+ log-wage gap, 2008--2025"), ("Elasticity", "Approximate firm-size elasticity")]:
    if rows:
        rows.append(r"    \midrule")
    rows.append(r"    \multicolumn{6}{l}{\textit{" + title + r"}} \\")
    for group in ("Formal", "Informal"):
        sd = select(extension_sensitivity, exercise=exercise, group=group, clustering="Sector-department")
        s = select(extension_sensitivity, exercise=exercise, group=group, clustering="Sector")
        assert abs(float(sd["estimate"])-float(s["estimate"])) < 1e-12
        rows.append(line([group, f'{float(sd["estimate"]):.3f}', f'{float(sd["std.error"]):.3f}', pvalue(sd), f'{float(s["std.error"]):.3f}', pvalue(s)]))
table("regression_preferred_extension_clustering_table.tex", "Clustering sensitivity of changes over time and elasticities",
      "tab:preferred-extension-clustering", "lrrrrr",
      ["Workers", "Estimate", "S.E. (AR)", "$p$ (AR)", "S.E. (Act.)", "$p$ (Act.)"], rows,
      r"AR denotes activity--region clustering and Act. denotes clustering by economic activity. The first panel reports the 2025 minus "
      r"2008 change in the log-wage contrast from Equation~(\ref{eq:benchmark-dynamics}) estimated jointly for both years, "
      r"not a percentage-point change. The second "
      r"panel reports slopes from Equation~(\ref{eq:preferred-elasticity}). Two-sided tests use 539 AR degrees of "
      r"freedom for the endpoint model, 558 for elasticities, and 16 for economic activity clustering in both models.")
print("Generated five preferred-model tables.")
