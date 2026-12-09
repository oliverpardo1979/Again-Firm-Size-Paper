"""Build appendix inference comparisons from validated aggregate audit outputs."""
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "replication/inference_audit_output"
SECTIONS = ROOT / "Paper/sections"


def read(name):
    with (OUT / name).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


conventional = read("conventional.csv")
include_bootstrap = "--include-bootstrap" in sys.argv
wild = read("wild_bootstrap.csv") if include_bootstrap else []
assert len(conventional) == 180
if include_bootstrap:
    assert len(wild) == 135


def select(rows, label, clustering):
    matches = [r for r in rows if r["contrast"] == label and r["clustering"] == clustering]
    assert len(matches) == 1, (label, clustering)
    return matches[0]


def pvalue(value):
    p = float(value)
    assert 0 <= p <= 1
    return "$<0.001$" if p < .001 else f"{p:.4f}"


panels = [
    ("A. Within-formality log-wage gaps", [
        ("Formal Solo/101+", "Formal solo/101+"),
        ("Informal Solo/101+", "Informal solo/101+"),
        ("Formal-minus-informal solo/101+", "Formal minus informal, solo/101+"),
        *[(f"Formal {size}/101+", f"Formal {size.replace('-', '--')}/101+")
          for size in ["2-3", "4-5", "6-10", "11-19", "20-30", "31-50", "51-100"]],
        ("Informal 11-19/101+", "Informal 11--19/101+"),
    ]),
    ("B. Formal-minus-informal log-wage gaps", [
        ("Formal-informal at " + size, size.replace("-", "--")) for size in ["Solo", "11-19", "101+"]
    ]),
    ("C. Change in the solo/101+ log-wage gap, 2008--2025", [
        (group + " change solo/101+ 2008-2025", group) for group in ["Formal", "Informal"]
    ]),
    ("D. Approximate firm-size elasticities", [
        (group + " elasticity", group) for group in ["Formal", "Informal", "Formal-minus-informal"]
    ]),
]


def line(values):
    return "    " + " & ".join(values) + r" \\"


def make_table(bootstrap):
    clusters = ["Sector", "Department", "Two-way sector + department"]
    if not bootstrap:
        clusters.insert(0, "Sector-department")
    headings = ["Contrast", "Estimate"] + (["$p$ (AR)"] if not bootstrap else [])
    headings += ["$p$ (Act.)", "$p$ (Reg.)", "$p$ (A+R)"]
    rows = []
    for title, entries in panels:
        if rows:
            rows.append(r"    \midrule")
        rows.append(r"    \multicolumn{" + str(len(headings)) + r"}{l}{\textit{" + title + r"}} \\")
        for key, display in entries:
            baseline = select(conventional, key, "Sector-department")
            values = [display, f'{float(baseline["estimate"]):.3f}']
            for cluster in clusters:
                r = select(wild if bootstrap else conventional, key, cluster)
                assert abs(float(r["estimate"]) - float(baseline["estimate"])) < 1e-8
                value = pvalue(r["p_wild"] if bootstrap else r["p"])
                if bootstrap:
                    assert int(r["finite_boot_t"]) + int(r["discarded_boot_t"]) == 9999
                    if int(r["discarded_boot_t"]):
                        value += f" ({int(r['finite_boot_t']):,})"
                values.append(value)
            rows.append(line(values))
    if bootstrap:
        filename = "regression_inference_bootstrap_table.tex"
        caption = "Wild cluster bootstrap tests for M0 benchmark contrasts"
        label = "tab:preferred-wild-bootstrap"
        notes = (
            r"Contrasts and specifications match Table~\ref{tab:preferred-clustering-comparison}. "
            r"Act. and Reg. denote economic activity and region clustering. A+R uses two-way covariance with bootstrap weights "
            r"drawn by economic activity. Tests are two-sided WCR11 with the null imposed, Rademacher weights, and 9,999 draws. "
            r"Parentheses report the number of valid draws when fewer than 9,999 were retained. "
            r"The tests are pointwise."
        )
    else:
        filename = "regression_inference_clustering_table.tex"
        caption = "Clustering sensitivity of M0 benchmark contrasts"
        label = "tab:preferred-clustering-comparison"
        notes = (
            r"Panels A--B use Equation~(\ref{eq:main}), C uses the joint endpoint model in "
            r"Equation~(\ref{eq:benchmark-dynamics}), and D uses Equation~(\ref{eq:preferred-elasticity}). "
            r"Estimates in A--C are in log points, not percentages or percentage-point changes. "
            r"AR denotes clustering by activity--region intersection and A+R denotes two-way clustering by economic activity and region. "
            r"Act. and Reg. denote clustering by economic activity or region alone. "
            r"Two-sided $t$ tests use the number of clusters minus one degree of freedom, "
            r"with the smaller cluster count for A+R."
        )
    spec = "@{}p{0.40\\textwidth}" + "r" * (len(headings) - 1) + "@{}"
    text = "\n".join([
        r"\begin{table}[htbp]", r"  \centering", "  \\caption{" + caption + "}",
        "  \\label{" + label + "}", r"  \small", r"  \setlength{\tabcolsep}{5pt}",
        "  \\begin{tabular}{" + spec + "}", r"    \toprule", line(headings),
        r"    \midrule", *rows, r"    \bottomrule", r"  \end{tabular}",
        r"  \vspace{0.3em}", r"  \begin{minipage}{0.98\textwidth}", r"    \footnotesize",
        "    Notes: " + notes, r"  \end{minipage}", r"\end{table}", "",
    ])
    (SECTIONS / filename).write_text(text, encoding="utf-8", newline="\n")


make_table(False)
if include_bootstrap:
    make_table(True)
print("Generated inference table from 19 audited contrasts. Bootstrap is opt-in.")
