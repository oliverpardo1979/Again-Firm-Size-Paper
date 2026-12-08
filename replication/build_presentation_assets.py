"""Export the paper's current equations, figures and tables to Beamer.

Run after compiling main.tex, then compile presentacion_javeriana.tex.
Generated TeX is committed, so Overleaf does not need Python.
"""

import csv
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "Slides/generated"
SOURCES = {}
TALK_EQUATIONS = {
    "eq:common-premium-geography": "equation_common",
    "eq:main": "equation_formality",
    "eq:status-size-no-formality": "equation_status_no_formality",
    "eq:status-size-formality": "equation_status_formality",
    "eq:common-time": "equation_common_time",
    "eq:status-size-year": "equation_status_year",
    "eq:preferred-dynamics": "equation_four_way",
}

# For the annual version of the paper's period model, p(i) is the survey year t(i).
ANNUAL_TIME_NOTATION = {
    r"p\in\mathcal P": r"\tau\in\mathcal T",
    r"\beta_{gp}": r"\beta_{g\tau}",
    r"p(i)=p": r"t(i)=\tau",
}

# Bottom margins in PDF points that contain printed figure notes below the axes or legend.
FIGURE_NOTE_TRIM = {
    "income_by_size_status_formality_en.pdf": 32,
    "status_size_no_formality.pdf": 49,
    "m2_coefficients_formal.pdf": 49,
    "m2_coefficients_informal.pdf": 49,
}


def group(text, start):
    """Read a balanced TeX brace group, including nested column specifications."""
    assert text[start] == "{"
    depth = 1
    end = start + 1
    while depth:
        if text[end] in "{}" and text[end - 1] != "\\":
            depth += 1 if text[end] == "{" else -1
        end += 1
    return text[start + 1:end - 1], end


def command(text, name):
    match = re.search(r"\\" + name + r"\s*\{", text)
    return group(text, match.end() - 1)[0] if match else ""


def expand(path):
    text = path.read_text(encoding="utf-8-sig")
    text = re.sub(r"(?<!\\)%[^\n]*", "", text)
    for label in re.findall(r"\\label\{([^}]+)\}", text):
        SOURCES[label] = path.relative_to(ROOT).as_posix()
    return re.sub(
        r"\\input\{([^}]+)\}",
        lambda m: expand(ROOT / (m[1] if m[1].endswith(".tex") else m[1] + ".tex")),
        text,
    )


def rows(text):
    """Split only top-level row endings, leaving shortstack cells intact."""
    result, start, depth, i = [], 0, 0, 0
    while i < len(text):
        if text.startswith(r"\\", i) and depth == 0:
            end = i + 2
            if end < len(text) and text[end] == "[":
                end = text.index("]", end) + 1
            result.append(text[start:i].strip())
            start = end
            i = end
            continue
        if text[i] in "{}" and (i == 0 or text[i - 1] != "\\"):
            depth += 1 if text[i] == "{" else -1
        i += 1
    tail = text[start:].strip()
    if tail:
        result.append(tail)
    return result


def small_se(text):
    return re.sub(r"\{\\scriptsize\s+\(([0-9.]+)\)\}", r"\\sereg{\1}", text)


def merge_se_rows(items):
    merged = []
    for row in items:
        if not row.strip():
            continue
        cells = row.split("&")
        if (merged and not cells[0].strip()
                and all(not c.strip() or re.fullmatch(r"\([\d.]+\)", c.strip()) for c in cells[1:])):
            previous = merged.pop().split("&")
            assert len(previous) == len(cells), (previous, cells)
            merged.append(" & ".join(
                p.strip() + (" " + r"\sereg{" + c.strip()[1:-1] + "}" if c.strip() else "")
                for p, c in zip(previous, cells)
            ))
        else:
            merged.append(small_se(row))
    return merged


def table_parts(block):
    block = block.replace(r"\\*", r"\\")
    start = block.index(r"\begin{tabular}") + len(r"\begin{tabular}")
    spec, end = group(block, start)
    body = block[end:block.index(r"\end{tabular}", end)].strip()
    head, body = body.split(r"\midrule", 1)
    body = body.replace(r"\bottomrule", "").strip()
    # Within-formality tables repeat the same header and controls on both panels.
    panels = re.split(r"\\midrule\s*(?=\\multicolumn\{\d+\}\{l\}\{\\textit\{(?:In)?[Ff]ormal workers)", body)
    if len(panels) == 2:
        footer = ""
        if r"\midrule" in panels[1]:
            panels[1], footer = panels[1].split(r"\midrule", 1)
            footer = r"\midrule" + footer
        result = [(head, p + footer) for p in panels]
    elif "A. Intended moves" in head:
        first, second = body.split(r"\multicolumn{5}{l}{\textit{B.", 1)
        first = re.sub(r"\\midrule\s*$", "", first)
        second = r"\toprule\multicolumn{5}{l}{\textit{B." + second
        # Panel B has its own column definitions, not Panel A's header.
        cut = second.index(r"\midrule", second.index(r"\midrule") + 1)
        result = [(head, first), (second[:cut], second[cut + len(r"\midrule"):])]
    else:
        items = merge_se_rows(rows(body))
        if any(label in block for label in (
            "tab:preferred-clustering-comparison", "tab:preferred-wild-bootstrap"
        )):
            # Keep each inference panel together, including its heading.
            groups = []
            for item in items:
                if re.search(r"\\multicolumn\{\d+\}\{l\}\{\\textit\{[A-D]\.", item):
                    groups.append([])
                groups[-1].append(item)
            chunks = [[]]
            for panel in groups:
                if chunks[-1] and len(chunks[-1]) + len(panel) > 13:
                    chunks.append([])
                chunks[-1].extend(panel)
        elif command(block, "label") == "tab:firm-size-local-geography-robustness":
            chunks = [items]  # Keep the size coefficients and the controls on the same slide.
        elif "descriptive-wage-gaps-2025" in block:
            chunks = [items[:8], items[8:16], items[16:]]
            chunks[2][0] = "Activity " + chunks[2][0]
        elif 13 < len(items) <= 18 and any(r"\midrule" in item for item in items[7:]):
            cut = max(i for i, item in enumerate(items) if r"\midrule" in item)
            chunks = [items[:cut], items[cut:]]
        else:
            chunks = [items[i:i + 13] for i in range(0, len(items), 13)]
        result = [(head, " \\\\\n".join(chunk) + r"\\") for chunk in chunks]
    output = []
    for header, part in result:
        part = " \\\\\n".join(merge_se_rows(rows(part))) + r"\\"
        part = re.sub(r"^(?:\s*\\midrule)+", "", part)
        output.append(r"\begin{tabular}{" + spec + "}\n" + header
                      + r"\midrule" + "\n" + part + "\n"
                      + r"\bottomrule\end{tabular}")
    return output


def longtable_parts(block):
    """Use one employment panel per slide, repeating the original column headings."""
    spec, _ = group(block, block.index(r"\begin{longtable}") + len(r"\begin{longtable}"))
    header = block[block.index(r"\toprule"):block.index(r"\endfirsthead")]
    end_footer = r"\endlastfoot" if r"\endlastfoot" in block else r"\endfoot"
    data = block.split(end_footer, 1)[1].split(r"\end{longtable}", 1)[0]
    panels = re.split(r"(?=\\multicolumn\{\d+\}\{l\}\{\\textit)", data)
    return [
        r"\begin{tabular}{" + spec + "}\n" + header + "\n" +
        panel.strip().removesuffix(r"\addlinespace").replace(r"\\*", r"\\").strip() +
        "\n" + r"\bottomrule\end{tabular}"
        for panel in panels if r"\textit" in panel
    ]


def export_income_table():
    """Project the four pooled-M2 assignments and the size-only comparison."""
    path = ROOT / "replication/status_output/income_scenarios.csv"
    with path.open(encoding="utf-8", newline="") as stream:
        scenarios = {r["scenario"]: r for r in csv.DictReader(stream)
                     if r["support"] == "unrestricted" and r["method"] == "predicted"}
    assignments = (
        ("formalize_same_size", "Informal to formal, same size"),
        ("formal_to_101", "Formal to formal 101+"),
        ("informal_to_101", "Informal to informal 101+"),
        ("combined_formal_101", "All workers to formal 101+"),
    )
    lines = [
        r"\begin{tabular}{@{}lrrr@{}}", r"\toprule",
        r" & & \multicolumn{2}{c}{Mean weekly income gain (\%)} \\",
        r"\cmidrule(l){3-4}",
        r"Assignment & \shortstack[r]{Workers reassigned\\(millions)} & Reassigned workers & All workers \\",
        r"\midrule",
    ]
    for key, label in assignments:
        row = scenarios[key]
        if key == "combined_formal_101":
            lines.append(r"\midrule")
        lines.append(f"{label} & {float(row['moved_workers']) / 1e6:.2f} & "
                     f"{float(row['mover_gain_pct']):.1f} & {float(row['gain_pct']):.1f}" + r" \\")
    lines.extend([r"\bottomrule", r"\end{tabular}"])
    (OUT / "reallocation_2025.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")

    gains = {key: float(row["gain_pct"]) for key, row in scenarios.items()}
    size_only = gains["formal_to_101"] + gains["informal_to_101"]
    lines = [r"\begin{tabular}{@{}lr@{}}", r"\toprule", r"Assignment & Change \\",
             r"\midrule",
             rf"All workers to 101+, keeping their formality & \textbf{{+{size_only:.1f}\%}} \\",
             rf"Informal workers to formal jobs, keeping their firm size & +{gains['formalize_same_size']:.1f}\% \\",
             rf"All workers to formal jobs in 101+ units & \textbf{{+{gains['combined_formal_101']:.1f}\%}} \\",
             r"\bottomrule", r"\end{tabular}"]
    (OUT / "income_movers.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    expanded = expand(ROOT / "main.tex")
    aux = (ROOT / "build/main.aux").read_text(encoding="utf-8")
    refs = dict(re.findall(r"\\newlabel\{([^}]+)\}\{\{([^}]+)\}", aux))
    citations = {"DiegmannMullerSchoefer2026": "Diegmann et al. (2026)"}
    reference_tex = [r"\newcommand{\paperref}[1]{\csname paperref@#1\endcsname}"]
    reference_tex += [r"\expandafter\def\csname paperref@" + key + r"\endcsname{" + value + "}"
                      for key, value in refs.items()]
    (OUT / "paper_references.tex").write_text("\n".join(reference_tex) + "\n", encoding="utf-8")
    for label, name in TALK_EQUATIONS.items():
        equation = re.search(
            r"\\begin\{equation\}\s*\\label\{" + re.escape(label) + r"\}\s*(.*?)\s*\\end\{equation\}",
            expanded, re.S,
        )
        if equation is None or label not in refs:
            raise ValueError(f"Missing manuscript equation {label}")
        body = equation[1]
        if label == "eq:common-time":
            for period, year in ANNUAL_TIME_NOTATION.items():
                if period not in body:
                    raise ValueError(f"Missing period notation {period} in {label}")
                body = body.replace(period, year)
        (OUT / f"{name}.tex").write_text(body + "\n", encoding="utf-8")
    aliases = {
        "tab:descriptive-core-size-2008-2025": "descriptive_firm_size.tex",
        "tab:firm-size-wage-premium-regressions": "sequential_controls.tex",
        "tab:firm-size-local-geography-robustness": "common_geography.tex",
        "tab:preferred-elasticities": "preferred_elasticities.tex",
    }
    expected_files = set()

    def resolve(text):
        text = re.sub(r"\\ref\{([^}]+)\}", lambda m: refs[m[1]], text)
        return re.sub(r"\\cite[tp]\{([^}]+)\}", lambda m: citations[m[1]], text)

    entries, frames = [], []
    table_pattern = r"\\begin\{(table|longtable)\}.*?\\end\{\1\}"
    for number, match in enumerate(re.finditer(table_pattern, expanded, re.S), 1):
        block = match[0]
        label, caption = command(block, "label"), command(block, "caption")
        assert str(number) == refs[label], (number, label, refs[label])
        parts = longtable_parts(block) if match[1] == "longtable" else table_parts(block)
        if label in aliases:
            assert len(parts) == 1, label
            (OUT / aliases[label]).write_text(resolve(parts[0]) + "\n", encoding="utf-8")
        if label == "tab:status-premiums":
            solo, other = parts
            assert "Solo relative to 101+" in solo and "11--19 relative to 101+" in other
            (OUT / "solo_by_status.tex").write_text(resolve(solo) + "\n", encoding="utf-8")
        notes_match = re.search(r"\\begin\{minipage\}\{[^}]+\}(.+?)\\end\{minipage\}", block, re.S)
        if notes_match:
            note_text = re.sub(r"^\s*(?:\\footnotesize|\\scriptsize)?\s*(?:Notes:\s*)?", "", notes_match[1])
        else:
            long_note = re.search(r"\{Notes:\s*(.*?)\}\\\\\\endlastfoot", block, re.S)
            note_text = long_note[1] if long_note else ""
        if match[1] == "longtable" and not note_text:
            source = (ROOT / SOURCES[label]).read_text(encoding="utf-8")
            after_table = source.split(r"\end{longtable}", 1)[1]
            if "Notes:" in after_table:
                note_text = after_table.split("Notes:", 1)[1].split(r"\endgroup", 1)[0]
        notes = resolve(note_text.strip())
        entry = {"number": number, "label": label, "source": SOURCES[label],
                 "sha256": hashlib.sha256((ROOT / SOURCES[label]).read_bytes()).hexdigest(),
                 "parts": len(parts)}
        entries.append(entry)
        for i, tabular in enumerate(parts, 1):
            filename = f"table_{number:02d}_{i}.tex"
            expected_files.add(filename)
            (OUT / filename).write_text("% Generated from " + SOURCES[label] + "\n" + resolve(tabular) + "\n", encoding="utf-8")
            suffix = f" ({i}/{len(parts)})" if len(parts) > 1 else ""
            frame = (r"\begin{frame}{\insertsectionhead" + suffix + "}\n"
                     + r"\begin{minipage}{\textwidth}\small\textbf{" + resolve(caption) + "}"
                     + r"\end{minipage}\par\vspace{0.15cm}" + "\n"
                     + r"\centering\begingroup\fontsize{8.5}{10}\selectfont" + "\n"
                     + r"\setlength{\tabcolsep}{4pt}\renewcommand{\arraystretch}{1.06}" + "\n"
                     + r"\begin{adjustbox}{max width=\textwidth,max totalheight=0.64\textheight}" + "\n"
                     + r"\input{Slides/generated/" + filename + "}\n"
                     + r"\end{adjustbox}\endgroup\par\vspace{0.10cm}" + "\n"
                     + r"{\fontsize{6.5}{7.5}\selectfont\raggedright " + notes + r"\par}" + "\n"
                     + r"\note{" + notes + "}\n"
                     + r"\end{frame}" + "\n")
            frames.append(frame)

    figures, figure_frames = [], []
    for number, match in enumerate(re.finditer(r"\\begin\{figure\}.*?\\end\{figure\}", expanded, re.S), 1):
        label = command(match[0], "label")
        name = re.search(r"\\includegraphics(?:\[[^]]*\])?\{([^}]+)\}", match[0])[1]
        name = name.replace(r"\figurelang", "en")
        assert str(number) == refs[label]
        assert (ROOT / "Paper/figures" / name).exists(), name
        figures.append({"number": number, "label": label, "file": name})
        caption = resolve(command(match[0], "caption"))
        trim = f"trim=0bp {FIGURE_NOTE_TRIM[name]}bp 0bp 0bp,clip," if name in FIGURE_NOTE_TRIM else ""
        figure_frames.append(
            r"\begin{frame}{\insertsectionhead}" + "\n" +
            rf"{{\small\textbf{{{caption}}}\par}}" + "\n" + r"\medskip\centering" + "\n" +
            rf"\includegraphics[{trim}width=.98\textwidth,height=.73\textheight,keepaspectratio]{{{name}}}" +
            "\n" + r"\end{frame}" + "\n")
    (OUT / "all_paper_figures.tex").write_text("\n".join(figure_frames), encoding="utf-8")
    (OUT / "all_paper_tables.tex").write_text("% Generated by replication/build_presentation_assets.py\n" + "\n".join(frames), encoding="utf-8")
    # Remove only obsolete files owned by this exporter after table renumbering.
    for stale in OUT.glob("table_[0-9][0-9]_*.tex"):
        if stale.name not in expected_files:
            assert stale.resolve().parent == OUT.resolve()
            assert stale.read_text(encoding="utf-8").startswith("% Generated from ")
            stale.unlink()
    summary_sources = export_income_table()
    (OUT / "coverage.json").write_text(json.dumps({
        "tables": entries, "figures": figures, "summary_sources": summary_sources
    }, indent=2) + "\n", encoding="utf-8")
    print(f"Exported {len(entries)} paper tables to {len(frames)} backup frames.")
    print(json.dumps(figures, indent=2))


if __name__ == "__main__":
    main()
