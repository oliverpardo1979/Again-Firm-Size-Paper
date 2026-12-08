"""Check presentation coverage, selected regression rows, and PDF layout logs."""

import argparse
import csv
import hashlib
import json
import math
import re
from pathlib import Path

from build_presentation_assets import ANNUAL_TIME_NOTATION, ROOT, TALK_EQUATIONS, expand, group

TALK_SECTIONS = ["Motivation", "Preview of Results", "Data", "Methodology", "Results", "Conclusions"]


def read(path):
    return path.read_text(encoding="utf-8-sig")


def table_body(text):
    start = text.index(r"\begin{tabular}") + len(r"\begin{tabular}")
    _, end = group(text, start)
    return text[end:text.index(r"\end{tabular}", end)]


def csv_rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def backup_coverage(paper, manifest):
    output = ROOT / "Slides/generated"
    figure_slides = read(output / "all_paper_figures.tex")
    table_slides = read(output / "all_paper_tables.tex")
    references = read(output / "paper_references.tex")
    figures = re.findall(r"\\begin\{figure\}.*?\\end\{figure\}", paper, re.S)
    tables = [m[0] for m in re.finditer(r"\\begin\{(table|longtable)\}.*?\\end\{\1\}", paper, re.S)]
    for blocks, entries in ((figures, manifest["figures"]), (tables, manifest["tables"])):
        assert [re.search(r"\\label\{([^}]+)\}", b)[1] for b in blocks] == [e["label"] for e in entries]
        for e in entries:
            assert f"paperref@{e['label']}\\endcsname{{{e['number']}}}" in references, e["label"]
    for entry in manifest["figures"]:
        assert (ROOT / "Paper/figures" / entry["file"]).is_file()
        assert "{" + entry["file"] + "}" in figure_slides
    for block, entry in zip(tables, manifest["tables"]):
        source = ROOT / entry["source"]
        assert hashlib.sha256(source.read_bytes()).hexdigest() == entry["sha256"], source
        parts = [f"table_{entry['number']:02d}_{i}.tex" for i in range(1, entry["parts"] + 1)]
        assert all("{Slides/generated/" + name + "}" in table_slides for name in parts)
        generated = "\n".join(read(output / name) for name in parts)
        if r"\begin{longtable}" in block:
            footer = r"\endlastfoot" if r"\endlastfoot" in block else r"\endfoot"
            body = block.split(footer, 1)[1].split(r"\end{longtable}")[0]
        else:
            body = table_body(block)
        def numbers(text):
            text = re.sub(r"\[[\d.]+(?:em|ex|pt|cm)\]", "", text)
            return set(re.findall(r"-?\d+(?:\.\d+)?\*{0,3}", text))
        assert numbers(body) <= numbers(generated), (entry["label"], numbers(body) - numbers(generated))


def validate_primary_sources(data, talk, backup, results, paper, manifest):
    output = ROOT / "Slides/generated"
    for label, name in TALK_EQUATIONS.items():
        body = paper.split(r"\label{" + label + "}", 1)[1].split(r"\end{equation}", 1)[0].strip()
        projected = read(output / f"{name}.tex").strip()
        if label == "eq:common-time":
            for period, year in ANNUAL_TIME_NOTATION.items():
                assert year in projected, year
                projected = projected.replace(year, period)
        assert body == projected, label

    # These tables use the same bodies as the numbered paper appendix.
    tables = {t["label"]: t for t in manifest["tables"]}
    for section, alias, label in (
        (data, "descriptive_firm_size", "tab:descriptive-core-size-2008-2025"),
        (results, "common_geography", "tab:firm-size-local-geography-robustness"),
        (results, "preferred_elasticities", "tab:preferred-elasticities"),
        (results, "solo_by_status", "tab:status-premiums"),
    ):
        assert re.search(r"\\resulttable(?:\[[^\]]*\])?\{" + alias + r"\}", section), alias
        first_part = output / f"table_{tables[label]['number']:02d}_1.tex"
        assert read(output / f"{alias}.tex") == read(first_part).split("\n", 1)[1], alias

    figures = {f["label"]: f["file"] for f in manifest["figures"]}
    for label in ("fig:income-status-formality-comparison", "fig:firm-size-by-status-formality-2025"):
        assert "{" + figures[label] + "}" in data, label
    # The formality results stay in the talk even when their equation is hidden.
    main_pairs = [("equation_common", ["common_geography"])]
    formality_figure = figures["fig:preferred-formality-premium"]
    assert talk.count("{" + formality_figure + "}") == 1
    if "{Slides/generated/equation_formality}" in talk:
        main_pairs.append(("equation_formality", [formality_figure]))
    annual_figure = figures["fig:common-time"]
    assert backup.count("{" + annual_figure + "}") == 1, annual_figure
    if "{" + annual_figure + "}" in talk:
        main_pairs.append(("equation_common_time", [annual_figure]))
    backup_pairs = [
        ("equation_status_no_formality", [figures["fig:status-size-no-formality"]] * 2),
        ("equation_status_formality",
         [figures["fig:m2-coefficients-formal"]] * 2 + [figures["fig:m2-coefficients-informal"]] * 2),
        ("equation_status_year", [figures["fig:status-size-year-2025"]]),
    ]
    for source, pairs, extra in ((talk, main_pairs, []), (backup, backup_pairs, ["equation_four_way"])):
        inputs = re.findall(r"\\input\{Slides/generated/(equation_\w+)\}", source)
        assert sorted(inputs) == sorted([equation for equation, _ in pairs] + extra), inputs
        frames = re.findall(r"\\begin\{frame\}.*?\\end\{frame\}", source, re.S)
        for equation, exhibits in pairs:
            i, = [i for i, frame in enumerate(frames) if "{Slides/generated/" + equation + "}" in frame]
            if equation == "equation_status_year":
                assert "{Slides/generated/equation_four_way}" in frames[i]
            for offset, exhibit in enumerate(exhibits, start=1):
                assert "{" + exhibit + "}" in frames[i + offset], (equation, exhibit)
    assert r"\coefficientpanels" not in talk and "{" + figures["fig:status-size-year-2025"] + "}" not in talk
    pooled_gradient = "{Slides/generated/status_gradient_pooled.pdf}"
    annual_gradient = "{Slides/generated/status_gradient_2025.pdf}"
    assert talk.count(pooled_gradient) == 1 and pooled_gradient not in backup
    assert backup.count(annual_gradient) == 1 and annual_gradient not in talk
    reallocation = talk.index(r"\subsection{Reallocation and productivity}")
    assert reallocation < talk.index("{reallocation_2025}") < talk.index(r"\section{Conclusions}")
    time = ROOT / "replication/time_output"
    periods = csv_rows(time / "period_changes.csv")
    solo, = [r for r in periods if r["group"] == "Common" and r["size"] == "Solo"]
    for key in ("early", "late"):
        assert f"{-float(solo[key]):.1f}\\%" in results
    status_slide = results.split("{" + figures["fig:status-size-year-2025"] + "}", 1)[1].split(r"\end{frame}", 1)[0]
    for r in csv_rows(time / "status_size_2025.csv"):
        if r["occupation"] in ("1", "4") and r["size"] == "Solo":
            assert r["year"] == "2025" and r["reportable"] == "True"
            assert f"{-float(r['premium']):.1f}\\%" in status_slide
    private = [r for r in csv_rows(time / "four_way_2025.csv")
               if r["occupation"] == "1" and r["formal"] == "0" and r["size"] in ("2-3", "51-100")]
    assert len(private) == 2
    for row in private:
        assert row["year"] == "2025" and f"{float(row['premium']):.1f}\\%" in results


def validate_wages(results, wage_items):
    outputs = ROOT / "replication/status_output"
    tables = ROOT / "Slides/generated"
    common = {r["model"]: r for r in csv_rows(ROOT / "replication/regression_output/contrasts.csv")
              if (r["reference"], r["size"], r["parameter"]) == ("101+", "Solo", "common")}
    common_item, formality_item, *status_items = wage_items
    assert len(status_items) <= 1
    assert f"{-float(common['geo_common4']['premium']):.0f}\\% less per hour" in common_item
    common_slide = results.split(r"\end{frame}", 1)[0]
    for model in ("geo_raw", "geo_worker", "geo_worker_formality", "geo_common4"):
        assert f"{-float(common[model]['premium']):.1f}\\%" in common_slide
    assert f"{float(common['geo_common4']['estimate']):.3f}" in common_slide

    contrasts = [r for r in csv_rows(outputs / "contrasts.csv")
                 if r["reference"] == "101+" and r["clustering"] == "Sector-department"]
    preview_gaps = dict(re.findall(r"\b(Informal|Formal) solo workers earn\s+\\idea\{(\d+)\\% less\}", formality_item))
    for r in contrasts:
        if r["model"] == "M0" and r["size"] == "Solo":
            assert f"{-float(r['premium']):.1f}\\%}} for {r['formality'].lower()} workers" in results
            assert preview_gaps[r["formality"]] == f"{-float(r['premium']):.0f}"
    gaps = {(int(r["occupation"]), r["model"], r["formality"], r["size"]): float(r["premium"])
            for r in contrasts if r["premium"] != "NA"}
    profile_columns = (("M1_no_formality", "Common within status"), ("M1", "Common within status"),
                       ("M2", "Formal"), ("M2", "Informal"))
    solo_table = read(tables / "solo_by_status.tex")
    for code, label in ((1, "Private-sector employees"), (4, "Own-account workers")):
        shortfall = -gaps[code, "M1_no_formality", "Common within status", "Solo"]
        if status_items:
            assert f"{shortfall:.1f}\\% for {label.lower()}" in status_items[0]
        row, = [line for line in solo_table.splitlines() if line.startswith(label + " &")]
        for column, (model, formality) in zip(row.split("&")[1:], profile_columns, strict=True):
            premium = gaps[code, model, formality, "Solo"]
            assert f"{premium:.1f}*" in column
            assert f"{-premium:.1f}\\%" in results
    for key in ((5, "M2", "Formal", "11-19"), (8, "M2", "Informal", "Solo")):
        assert f"{-gaps[key]:.1f}\\% less" in results
    own_account = [r for r in csv_rows(outputs / "cells_pooled.csv") if r["occupation"] == "4"]
    paper_results = read(ROOT / "Paper/sections/status_results.tex")
    pooled = {(r["occupation"], r["size"]): r for r in contrasts if r["model"] == "M1_no_formality"}
    frames = re.findall(r"\\begin\{frame\}.*?\\end\{frame\}", results, re.S)
    pooled_frames = "\n".join(frame for frame in frames if "{status_size_no_formality.pdf}" in frame)
    for source, unit, keys in (
        (paper_results, " percent", (("1", "2-3"), ("1", "51-100"), ("4", "Solo"), ("4", "51-100"))),
        (pooled_frames, r"\%", (("1", "2-3"), ("1", "51-100"), ("8", "51-100"))),
    ):
        for key in keys:
            assert f"{-float(pooled[key]['premium']):.1f}{unit}" in source
    day_laborers = pooled["8", "51-100"]
    assert float(day_laborers["ci_low"]) < 0 < float(day_laborers["ci_high"]) and "interval includes zero" in pooled_frames
    for size in ("Solo", "101+"):
        weights = {r["formal"]: float(r["weight_sum"]) for r in own_account if r["size"] == size}
        pct = 100 * weights["1"] / sum(weights.values())
        assert f"{pct:.1f}\\%" in results and f"{pct:.1f} percent" in paper_results

    elasticities = read(tables / "preferred_elasticities.tex")
    for specification in ("Common-slope model", "Observable worker controls"):
        estimate = re.search(specification + r" & (0\.\d+)", elasticities)[1]
        assert estimate + r"\%" in results
    if "Ortiz, Uribe and Badillo" in results:
        prior = 100 * (1 - math.exp(-0.4103))
        assert f"{prior:.1f}\\% less per hour" in results


def validate_scenarios(results, income_table, reallocation_item):
    """Rebuild each assignment from the M2 cell intercepts and baseline income."""
    outputs = ROOT / "replication/status_output"
    coefficients = {r["term"][5:]: float(r["coefficient"]) for r in csv_rows(outputs / "coefficients.csv")
                    if r["model"] == "M2" and r["term"].startswith("osf::")}
    coefficients["o1_g09_f1"] = 0.0  # Omitted formal private employee in 101+.
    origins = csv_rows(outputs / "income_origin_aggregates.csv")
    baseline = sum(float(r["predicted_income"]) for r in origins)
    population = sum(float(r["workers"]) for r in origins)
    assert f"{population / 1e6:.2f} million workers" in read(ROOT / "Slides/generated/all_paper_tables.tex")
    productivity = 22.2  # OECD 2024 GDP per hour, US = 100.
    # The fifth calculation supplies the size-only productivity comparison.
    assignments = (
        ("Informal to formal, same size", None, False, True),
        ("Formal to formal 101+", 1, True, False),
        ("Informal to informal 101+", 0, True, False),
        ("All workers to formal 101+", None, True, True),
        (None, None, True, False),
    )
    expected_rows = []
    for assignment, eligible_formality, move_size, formalize in assignments:
        income_change = moved_workers = moved_baseline = 0.0
        for r in origins:
            current_formality = int(r["formal"])
            if eligible_formality is not None and current_formality != eligible_formality:
                continue
            size = 9 if move_size else int(r["size_id"])
            formal = 1 if formalize else current_formality
            dest = f"o{r['occupation']}_g{size:02d}_f{formal}"
            if dest == r["origin"]:
                continue
            old = float(r["predicted_income"])
            income_change += old * math.expm1(coefficients[dest] - coefficients[r["origin"]])
            moved_workers += float(r["workers"])
            moved_baseline += old
        gain = 100 * income_change / baseline
        if assignment is not None:
            expected_rows.append((assignment, f"{moved_workers / 1e6:.2f}",
                                  f"{100 * income_change / moved_baseline:.1f}", f"{gain:.1f}"))
        if move_size and eligible_formality is None:
            assert f"{gain:.1f}\\%" in results
            level = productivity * (1 + income_change / baseline)
            assert f"{level:.1f}\\% of the US level" in results
        if move_size and formalize:
            assert f"{100*(100-level)/(100-productivity):.0f}\\% of the productivity gap" in results
            assert f"{{{gain:.0f}\\%}}" in reallocation_item
            assert f"{{{level:.0f}\\% of the US level}}" in reallocation_item
    rows = re.findall(r"^([^&\n]+) & ([\d.]+) & ([\d.]+) & ([\d.]+) \\\\$", income_table, re.M)
    assert rows == expected_rows, (rows, expected_rows)


def validate():
    manifest = json.loads(read(ROOT / "Slides/generated/coverage.json"))
    main = read(ROOT / "presentacion_javeriana.tex")
    results = read(ROOT / "Slides/main_results.tex")
    backup_source = read(ROOT / "Slides/status_backup.tex")
    talk = main.split(r"\begin{document}", 1)[1].split(r"\ifdefined\showpaperappendix", 1)[0]
    talk = talk.replace(r"\input{Slides/main_results}", results)
    talk = re.sub(r"(?m)^\s*%.*$", "", talk)
    talk, includes = talk.split(r"\appendix", 1)
    assert includes.count(r"\input{Slides/status_backup}") == 1
    backup = re.sub(r"(?m)^\s*%.*$", "", backup_source)
    assert not re.search(r"\\hfill\s+(?:Figures?|Tables?|Equations?)\b", talk + backup)
    assert re.findall(r"\\section\{([^}]+)\}", talk) == TALK_SECTIONS
    assert re.findall(r"\\section\{([^}]+)\}", backup) == ["Backup"]
    sections = re.split(r"\\section\*?\{([^}]+)\}", talk + backup)
    opening = sections[0]
    assert opening.count(r"\begin{frame}") == 2 and r"\begin{frame}{Contents}" in opening
    assert r"\tableofcontents" in opening.split(r"\begin{frame}{Contents}", 1)[1]
    for name, content in zip(sections[1::2], sections[2::2]):
        frames = re.findall(r"\\begin\{frame\}(.*?)\\end\{frame\}", content, re.S)
        assert frames, name
        for frame in frames:
            if name == "Conclusions" and frame.startswith("[plain") and "Thank you" in frame:
                continue
            assert frame.startswith(r"{\insertsectionhead}"), name
            if "{Slides/generated/equation_" in frame:
                assert name in ("Methodology", "Backup")
            evidence = any(marker in frame for marker in (
                r"\includegraphics", r"\begin{tabular}", r"\resulttable", r"\coefficientpanels"))
            assert evidence or (r"\begin{itemize}" in frame and r"\item " in frame), name
    refs = read(ROOT / "Slides/generated/paper_references.tex")
    for label in re.findall(r"\\paperref\{([^}]+)\}", talk + backup):
        assert f"paperref@{label}\\endcsname" in refs, label
    for source, digest in manifest["summary_sources"].items():
        assert hashlib.sha256((ROOT / source).read_bytes()).hexdigest() == digest, source
    paper = expand(ROOT / "main.tex")
    backup_coverage(paper, manifest)
    section_content = dict(zip(sections[1::2], sections[2::2]))
    sources = results + "\n" + backup_source
    validate_primary_sources(section_content["Data"], talk, backup, sources, paper, manifest)
    *wage_items, reallocation_item = re.findall(
        r"\\item\s+(.*?)(?=\\item\s|\\end\{itemize\})", section_content["Preview of Results"], re.S)
    validate_wages(sources, wage_items)
    validate_scenarios(results, read(ROOT / "Slides/generated/reallocation_2025.tex"), reallocation_item)
    for path in (ROOT / "build/presentacion_javeriana.log", ROOT / "build/talk-backup/presentacion_con_anexo.log"):
        if path.exists():
            defects = re.findall(r".*(?:Overfull|undefined references|Undefined control sequence|Missing character).*", read(path))
            assert not defects, "\n".join(defects)
    frame_count = talk.count(r"\begin{frame}")
    backup_count = backup.count(r"\begin{frame}")
    print(f"PASS: {frame_count} main slides and {backup_count} backup slides, contents, section titles, and bullets.")
    print(f"PASS: {len(manifest['figures'])} current paper figures and {len(manifest['tables'])} tables.")
    print(f"PASS: {len(TALK_EQUATIONS)} manuscript equations, main tables and figures, GEIH estimates, literature benchmarks, and M2 reallocation arithmetic.")


def validate_figure_crops():
    """Check the original vector art inside each audience-visible crop."""
    import pypdfium2 as pdfium
    from pypdf import PdfReader

    backup = read(ROOT / "Slides/status_backup.tex")
    outputs = ROOT / "replication/status_output"
    cells = csv_rows(outputs / "cells_pooled.csv")
    model_n, = [int(r["n"]) for r in csv_rows(outputs / "model_statistics.csv") if r["model"] == "M2"]
    assert sum(int(r["n"]) for r in cells) == model_n
    # Read the employment share from the chart itself, independently of its slide caption.
    cells_2025 = [r for r in csv_rows(outputs / "cells_by_year.csv") if r["anio"] == "2025"]
    own_account = [r for r in cells_2025 if (r["occupation"], r["formal"]) == ("4", "0")]
    solo_workers = sum(float(r["workers"]) for r in own_account if r["size_id"] == "1")
    solo_percent = 100 * solo_workers / sum(float(r["workers"]) for r in own_account)
    chart = PdfReader(ROOT / "Paper/figures/firm_size_by_status_formality_2025_en.pdf")
    heatmap = chart.pages[0].extract_text(extraction_mode="layout")
    row_prefix = r"Own-account[^\n]*\n\s*workers\s+Informal\s+"
    assert re.search(row_prefix + re.escape(f"{solo_percent:.1f}") + r"\b", heatmap)
    labels = csv_rows(ROOT / "replication/employment_status_labels.csv")
    charts = (("status_size_no_formality.pdf", None), ("m2_coefficients_formal.pdf", "1"),
              ("m2_coefficients_informal.pdf", "0"))
    for period, sample in (("pooled", cells), ("2025", cells_2025)):
        with pdfium.PdfDocument(ROOT / f"Slides/generated/status_gradient_{period}.pdf") as document:
            page = document[0]
            words = page.get_textpage()

            def label_position(label):
                match = words.search(label, match_case=True)
                start, _ = match.get_next()
                assert match.get_next() is None, label
                left, bottom, _, _ = words.get_charbox(start)
                return left, bottom

            mid_x = (label_position("Formal")[0] + label_position("Informal")[0]) / 2
            mid_y = (label_position("Private-sector")[1] + label_position("Own-account")[1]) / 2
            for code, bottom, top in (("1", mid_y, page.get_height()), ("4", 0, mid_y)):
                for formal, left, right in (("1", 0, mid_x), ("0", mid_x, page.get_width())):
                    n = sum(int(r["n"]) for r in sample if (r["occupation"], r["formal"]) == (code, formal))
                    panel = words.get_text_bounded(left, bottom, right, top)
                    assert re.findall(r"N = [\d,]+", panel) == [f"N = {n:,}"], (period, code, formal)
            text = words.get_text_bounded()
            assert "Hourly earnings gap (log points, 101+ = 0)" in text and "Firm size (workers)" in text
            for tick in ("Solo", "2–3", "4–5", "6–10", "11–19", "20–30", "31–50", "51–100"):
                assert text.count(tick) == 2, (period, tick)
    for filename, formal in charts:
        crops = re.findall(r"\\coefficientpanels\{([^}]+)\}\{" + re.escape(filename) + r"\}", backup)
        assert len(crops) == 2, filename
        with pdfium.PdfDocument(ROOT / "Paper/figures" / filename) as document:
            page = document[0]
            words = page.get_textpage()
            for crop, group_labels in zip(crops, (labels[:4], labels[4:]), strict=True):
                left, bottom, right, top = [float(v.removesuffix("bp")) for v in crop.split()]
                text = words.get_text_bounded(left, bottom, page.get_width() - right, page.get_height() - top)
                for tick in ("Solo", "2–3", "4–5", "6–10", "11–19", "20–30", "31–50", "51–100", "101+", "(N ="):
                    assert text.count(tick) == len(group_labels), (filename, tick)
                for label in group_labels:
                    n = sum(int(r["n"]) for r in cells if r["occupation"] == label["code"]
                            and (formal is None or r["formal"] == formal))
                    assert f"{label['en']} (N = {n:,})" in text, (filename, label)
    print(f"PASS: both four-panel matrices and all {len(charts) * len(labels)} backup panels contain their counts and size labels.")


def render():
    import pypdfium2 as pdfium
    from PIL import Image, ImageDraw
    from pypdf import PdfReader

    pdf_path = ROOT / "build/presentacion_javeriana.pdf"
    output = ROOT / "build/slides_qa"
    output.mkdir(exist_ok=True)
    pdf = pdfium.PdfDocument(str(pdf_path))
    reader = PdfReader(pdf_path)
    text_pages = [page.extract_text() or "" for page in reader.pages]
    headings = [text.splitlines()[0].strip() for text in text_pages]
    links = [ref.get_object()["/A"]["/D"] for ref in reader.pages[1]["/Annots"]]
    destinations = [reader.get_destination_page_number(reader.named_destinations[link]) for link in links]
    assert destinations == [headings.index(section) for section in TALK_SECTIONS]
    thanks, = [i for i, title in enumerate(headings) if title == "Thank you"]
    assert headings[thanks - 1:thanks + 2] == ["Conclusions", "Thank you", "Backup"]
    assert all(title == "Backup" or title.startswith("Appendix") for title in headings[thanks + 1:])
    contact_links = [ref.get_object()["/A"].get("/URI") for ref in reader.pages[thanks].get("/Annots", [])]
    assert "mailto:pardoo@javeriana.edu.co" in contact_links
    for site in ("https://www.javeriana.edu.co/centro-competitividad", "https://oliverpardoeconomia.com"):
        assert contact_links.count(site) == 2, site  # Printed address and QR code.
    print(f"PASS: all {len(TALK_SECTIONS)} PDF contents links open the first slide of their section.")
    validate_figure_crops()
    index = []
    for i, text in enumerate(text_pages, 1):
        index.append({"page": i, "title": text.splitlines()[0] if text else ""})
    (output / "page_index.json").write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
    for offset in range(0, len(pdf), 20):
        sheet = Image.new("RGB", (1600, 1250), "#d6d6d6")
        draw = ImageDraw.Draw(sheet)
        for j in range(offset, min(offset + 20, len(pdf))):
            page = pdf[j]
            bitmap = page.render(scale=1.8)
            img = bitmap.to_pil().convert("RGB")
            img.save(output / f"slide_{j + 1:03d}.png")
            img.thumbnail((390, 220))
            x, y = ((j - offset) % 4) * 400 + 5, ((j - offset) // 4) * 250 + 22
            sheet.paste(img, (x, y))
            draw.text((x, y - 18), f"Page {j + 1}", fill="black")
            bitmap.close()
            page.close()
        sheet.save(output / f"contact_{offset // 20 + 1:02d}.png")
    print(f"Rendered {len(pdf)} PDF pages to {output}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--render", action="store_true")
    args = parser.parse_args()
    validate()
    if args.render:
        render()
