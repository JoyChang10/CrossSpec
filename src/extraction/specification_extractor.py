"""Extract and score the four visually reviewed manufacturer pilot layouts."""

import argparse
from collections import Counter
import csv
from dataclasses import asdict
from decimal import Decimal
import json
from pathlib import Path
import re

from src.extraction.pdf_parser import parse_pdf


FIELDS = ("manufacturer", "family", "model", "nominal_size_ft", "actual_dimensions_in", "mounting",
          "watts", "lumens", "cct_k", "cri", "voltage_v", "dimming")
ACCEPTED = {"included", "duplicate"}
NUMBER = r"\d+(?:\.\d+)?"


def observation(value, raw, page, locator, qualifier=""):
    return {"value": str(value), "raw": raw, "page": page, "locator": locator, "qualifier": qualifier}


def locate(pdf, page, pattern, locator, value=None, qualifier=""):
    match = re.search(pattern, pdf.page(page).text, re.I)
    if match is None:
        return None
    return observation(match[1].replace(",", "") if value is None else value, match[0], page, locator, qualifier)


def select_table(pdf, page, header):
    matches = [table for table in pdf.page(page).tables
               if table.rows and header in " ".join(cell or "" for cell in table.rows[0][:2])]
    if len(matches) != 1:
        raise ValueError(f"expected one table for {header!r} on page {page}")
    return matches[0]


def issue(pdf, page, code, detail, **extra):
    return {"document_id": pdf.document_id, "page": page, "code": code, "detail": detail, **extra}


def achieva(pdf, model):
    table = select_table(pdf, 2, "Catalog Number")
    expected = ["Size", "Catalog Number", "Pack", "Lumen Setting", "CCT", "CRI (Min)", "Delivered Nominal Lumens", "Watts"]
    if [" ".join((cell or "").split()) for cell in table.rows[0][:8]] != expected:
        raise ValueError("round-lens table header changed")
    records = []
    active_model = level = size = None
    anchor_row = None
    for row_number, row in enumerate(table.rows[2:], 3):
        nominal, catalog, _, setting, cct, cri, lumens, watts = row[:8]
        # pdfplumber uses None for cells covered by merged table cells.
        if catalog is not None:
            active_model, level, size, anchor_row = catalog, None, nominal, row_number
        if active_model != model or size != "2x4":
            continue
        if setting is not None:
            level = setting.casefold()
        if level not in {"low", "medium", "high"} or not re.fullmatch(r"\d{4}K", cct or ""):
            raise ValueError(f"unsupported round-lens row format at table {table.number}, row {row_number}")
        locator = f"table {table.number}, row {row_number}; model block row {anchor_row}"
        records.append((f"achieva:{level}:{cct[:-1]}", "explicit_setting", {
            "nominal_size_ft": observation(size, size, 2, locator),
            "watts": observation(watts, watts, 2, f"{locator}, Watts", "W"),
            "lumens": observation(lumens, lumens, 2, f"{locator}, Delivered Nominal Lumens", "nominal lm"),
            "cct_k": observation(cct[:-1], cct, 2, f"{locator}, CCT"),
            "cri": observation(f">={cri}", cri, 2, f"{locator}, CRI (Min)", "minimum"),
            "mounting": locate(pdf, 1, r"(Grid/Lay-in\s+Standard)", "Ceiling Compatibility", "recessed-grid"),
            "voltage_v": locate(pdf, 1, r"(120-277)V UNV", "Top Product Features", qualifier="V range"),
            "dimming": locate(pdf, 1, r"(0-10V) dimming to 5%", "Top Product Features", "0-10 V", "standard down to 5%"),
        }, 2, locator))
    repeated = {key for key, count in Counter(r[0] for r in records).items() if count > 1}
    issues = [issue(pdf, 2, "repeated_setting", "All occurrences withheld. A distinct CCT may not be inferred.",
                    configuration_id=key, locators=[r[4] for r in records if r[0] == key]) for key in sorted(repeated)]
    return [row for row in records if row[0] not in repeated], issues


def rab(pdf, model):
    if model not in pdf.page(1).text.splitlines()[:3]:
        raise ValueError("fixed model is absent from the RAB title")
    fields = {
        "nominal_size_ft": locate(pdf, 2, r"(2X4)\s*=", "Ordering Matrix / Housing Size", "2x4"),
        "mounting": locate(pdf, 1, r"(Recessed into T-grid ceiling)", "Installation / Mounting", "recessed-grid"),
        "watts": locate(pdf, 1, rf"Input Watts\s+({NUMBER})W", "Driver Info / Input Watts", qualifier="input W; nominal LED watts separate"),
        "lumens": locate(pdf, 1, r"Lumens\s+([\d,]+)\s*lm", "LED Info / Lumens"),
        "cct_k": locate(pdf, 1, r"Color Temp\s+(\d{4})K", "LED Info / Color Temp"),
        "cri": locate(pdf, 1, r"Color Accuracy\s+(\d+) CRI", "LED Info / Color Accuracy"),
        "voltage_v": locate(pdf, 1, r"(120-277)V,\s*50/60", "Electrical / Driver", qualifier="V range"),
        "dimming": locate(pdf, 1, r"Dimming:\s*(0-10V), standard down to 10%", "Electrical / Dimming", "0-10 V", "standard down to 10%"),
    }
    return [("rab:fixed", "fixed_sku", fields, 1, "model title and RAB header")], [
        issue(pdf, 2, "drawing_only_dimensions", "The footprint in the drawing has no extractable dimensions text.")]


def earth(pdf, model):
    text = pdf.page(1).text
    if model not in text:
        raise ValueError("EarthTronics model is absent")
    levels = re.search(r"LUMEN LEVEL:\s*(.*?)\s*DLC", text, re.S | re.I)
    prose = re.search(r"as well as\s+([\d ,]+or\s+\d+)\s+lumen levels", text, re.I)
    if not (levels and prose):
        raise ValueError("the lumen-level table and its prose cross-check are required")
    pairs = re.findall(r"(\d+) lumens\s*[-–]\s*(\d+) watts", levels[1])
    prose_lumens = set(re.findall(r"\d+", prose[1]))
    actual = re.search(rf"Dimensions:\s*({NUMBER})[”\"]L x ({NUMBER})[”\"]W x ({NUMBER})[”\"]H", text)
    common = {
        "nominal_size_ft": locate(pdf, 1, r"LED Troffer (2x4)", "product title"),
        "actual_dimensions_in": observation("x".join(actual.groups()), actual[0], 1, "Product Details / Dimensions", "L/W/H in") if actual else None,
        "mounting": locate(pdf, 1, r"(Easily installs in drop ceiling T-bar grids)", "Product Features", "recessed-grid"),
        "cri": locate(pdf, 1, r"CRI:\s*(\d+)", "Specifications / Light", qualifier="product-level"),
        "voltage_v": locate(pdf, 1, r"Voltage:\s*(120-277)VAC", "Specifications / Electrical", qualifier="V range"),
        "dimming": locate(pdf, 1, r"Dimming:\s*(0-10V)", "Specifications / Light", "0-10 V"),
    }
    rows = []
    conflicts = []
    for index, (lumens, watts) in enumerate(pairs, 1):
        if lumens not in prose_lumens:
            conflicts.append(f"Lumen Level pair {index}")
            continue
        locator = f"Lumen Level / pair {index}"
        raw = f"{lumens} lumens - {watts} watts"
        rows.append((f"earth:{watts}w", "explicit_pair", {**common,
                     "watts": observation(watts, raw, 1, locator), "lumens": observation(lumens, raw, 1, locator)},
                     1, "wordmark, title, model-number box"))
    return rows, [issue(pdf, 1, "conflicting_lumens", "Only pairs corroborated by the product description were retained.", locators=conflicts)] if conflicts else []


def tcp(pdf, model):
    table = select_table(pdf, 7, "Catalog Ordering Matrix")
    if len(table.rows) != 3 or model not in table.rows[0][0] or len(table.rows[2]) < 6:
        raise ValueError("TCP table layout or model anchor changed")
    cells = table.rows[2]
    raw = cells[4] or ""
    power = re.fullmatch(r"SW3\s*=\s*((?:\d+W/)*\d+W)\s*\(((?:\d+L/)*\d+L)\)?", raw.strip())
    if not power or [" ".join((cell or "").split()) for cell in table.rows[1][:5]] != ["FAMILY", "SIZE", "VOLTAGE", "DIMMING", "WATTAGE1,2"]:
        raise ValueError("TCP SW3 paired lists or headers are absent")
    watts, lumens = (re.findall(r"\d+", group) for group in power.groups())
    if len(watts) != 4 or len(lumens) != 4 or len(set(watts)) != 4:
        raise ValueError("TCP SW3 step count is not the four documented pairs")
    locator = f"table {table.number}, row 3, SW3 wattage / corresponding lumen lists"
    sizes = re.findall(rf"({NUMBER})”", pdf.page(8).text)
    actual = observation("x".join(sizes), ", ".join(f'{x}”' for x in sizes), 8,
                         "Dimensions and Mounting Data", "L/W/H in; figure, not photometric item") if len(sizes) == 3 else None
    base = {
        "nominal_size_ft": observation("2x4", cells[1], 7, f"table {table.number}, row 3, Size") if re.fullmatch(r"4 = 2[’'] x 4[’']", cells[1] or "") else None,
        "actual_dimensions_in": actual,
        "mounting": locate(pdf, 7, r"(T-grid ceilings)", "Applications", "recessed-grid"),
        "cri": locate(pdf, 2, r"CRI\s*\.{2,}\s*(>\s*\d+)", "Specifications / CRI", qualifier="strict lower bound; family-level"),
        "voltage_v": observation("120-277", cells[2], 7, f"table {table.number}, row 3, Voltage", "V range") if "120V-277V" in re.sub(r"\s+", "", cells[2] or "") else None,
        "dimming": observation("0-10 V", cells[3], 7, f"table {table.number}, row 3, Dimming") if "0-10V" in re.sub(r"\s+", "", cells[3] or "") else None,
    }
    return [(f"tcp:{w}w", "explicit_pair", {**base,
             "watts": observation(w, raw, 7, locator, "nominal W; footnote 2 states ±5%"),
             "lumens": observation(lm, raw, 7, locator, "approximate lm; footnote 1")}, 7, locator)
            for w, lm in zip(watts, lumens, strict=True)], []


TEMPLATES = {"24ARS-L3C3-UNV": achieva, "T34-2X4-30N/D10": rab, "LTF2X4WSCCT1": earth, "TRV4UZDSW3CCT": tcp}


def candidates(pdf, source):
    rows, issues = TEMPLATES[source["model"]](pdf, source["model"])
    result = []
    for key, kind, values, page, locator in rows:
        values = {name: item for name, item in values.items() if item is not None}
        if not all(name in values for name in ("nominal_size_ft", "watts", "lumens")) or (kind != "explicit_pair" and "cct_k" not in values):
            issues.append(issue(pdf, page, "incomplete_setting", "Required setting evidence was absent", configuration_id=key))
            continue
        if not all(re.fullmatch(NUMBER, values[name]["value"]) and Decimal(values[name]["value"]) > 0 for name in ("watts", "lumens")):
            issues.append(issue(pdf, page, "invalid_quantity", "Nonpositive or unparseable W/lm value", configuration_id=key))
            continue
        values.update({name: observation(source[name], source[name], page, locator, "manifest identity anchored to the reviewed PDF")
                       for name in ("manufacturer", "family", "model")})
        result.append({"configuration_id": key, "document_id": pdf.document_id, "source_url": source["url"],
                       "kind": kind, "attributes": {field: values.get(field) for field in FIELDS}})
    return result, issues


def indexed(rows):
    index = {row["configuration_id"]: row for row in rows}
    if len(index) != len(rows) or "" in index:
        raise ValueError("empty or duplicate configuration ID")
    return index


def compare(reference, extracted, page_counts):
    if not reference:
        raise ValueError("the benchmark reference is empty")
    gold, observed = indexed(reference), indexed(extracted)
    scores = {field: {"expected": 0, "compared": 0, "correct": 0, "incorrect": 0, "missing": 0,
                      "unknown_reference": 0, "predictions_on_unknown": 0} for field in FIELDS}
    differences = []
    for key, row in gold.items():
        if row["document_id"] not in page_counts or not row["source_url"]:
            raise ValueError(f"reference source is absent for {key}")
        evidence = json.loads(row["evidence_json"])
        candidate = observed.get(key)
        if candidate and (candidate["document_id"], candidate["source_url"], candidate["kind"]) != (
                row["document_id"], row["source_url"], row["kind"]):
            raise ValueError(f"source or configuration kind does not match for {key}")
        for field, counts in scores.items():
            expected = row[field]
            item = candidate["attributes"][field] if candidate else None
            if not expected:
                counts["unknown_reference"] += 1
                if item:
                    counts["predictions_on_unknown"] += 1
                    differences.append({"configuration_id": key, "field": field, "status": "unscored_prediction",
                                        "source": item})
                continue
            source = evidence.get(field, {})
            if (source.get("value") != expected or not source.get("raw") or not source.get("locator")
                    or not 1 <= source.get("page", 0) <= page_counts[row["document_id"]]):
                raise ValueError(f"reference evidence missing or inconsistent for {key} / {field}")
            counts["expected"] += 1
            if item is None:
                counts["missing"] += 1
                differences.append({"configuration_id": key, "field": field, "status": "missing", "reference": source})
                continue
            counts["compared"] += 1
            if expected == item["value"]:
                counts["correct"] += 1
            else:
                counts["incorrect"] += 1
                differences.append({"configuration_id": key, "field": field, "status": "incorrect", "reference": source,
                                    "source": item})
    return {"reference_rows": len(gold), "candidate_rows": len(observed),
            "missing_configurations": sorted(gold.keys() - observed.keys()),
            "unscored_configurations": sorted(observed.keys() - gold.keys()),
            "reference_review_status": dict(Counter(row["review_status"] for row in gold.values())),
            "by_attribute": scores, "differences": differences}


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream, strict=True))


def write_report(path, report):
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def run(manifest, pdf_dir, gold, output):
    sources = {}
    for row in read_csv(manifest):
        if row["status"] in ACCEPTED:
            current = sources.setdefault(row["document_id"], row)
            if row["model"] in TEMPLATES and current["model"] not in TEMPLATES:
                sources[row["document_id"]] = row
    if not sources:
        raise ValueError("manifest has no accepted documents")

    page_reports, extracted, issues, counts = [], [], [], {}
    failures = 0
    for document_id, source in sources.items():
        try:
            path = pdf_dir / source["filename"]
            if path.resolve().parent != pdf_dir.resolve():
                raise ValueError("manifest PDF is outside the input folder")
            pdf = parse_pdf(path, document_id, source["sha256"])
            if len(pdf.pages) != int(source["pages"]):
                raise ValueError("PDF page count differs from the manifest")
        except Exception as exc:
            failures += 1
            issues.append({"document_id": document_id, "code": "pdf_failure", "detail": str(exc)})
            continue
        counts[document_id] = len(pdf.pages)
        page_reports.append({"document_id": document_id, "source_url": source["url"], "pages": [asdict(page) for page in pdf.pages]})
        issues.extend({"document_id": document_id, **item} for item in pdf.issues)
        if source["model"] not in TEMPLATES:
            issues.append(issue(pdf, None, "layout_not_benchmarked", "Text and tables captured. No reviewed setting template for this model."))
            continue
        try:
            rows, notes = candidates(pdf, source)
            if not rows:
                raise ValueError("reviewed template produced no safe candidates")
        except (ValueError, IndexError, TypeError) as exc:
            failures += 1
            issues.append(issue(pdf, None, "template_failure", str(exc)))
        else:
            extracted.extend(rows)
            issues.extend(notes)

    output.mkdir(parents=True, exist_ok=True)
    write_report(output / "page_evidence.json", page_reports)
    write_report(output / "candidate_configurations.json", extracted)
    write_report(output / "extraction_issues.json", issues)
    comparison_path = output / "comparison_report.json"
    try:
        report = compare(read_csv(gold), extracted, counts)
    except (OSError, ValueError, KeyError, csv.Error) as exc:
        write_report(comparison_path, {"status": "failed", "error": str(exc), "processing_failures": failures})
        raise
    report.update(documents_parsed=len(counts), pages_parsed=sum(counts.values()), processing_failures=failures)
    report["status"] = "partial" if failures else "measured"
    write_report(comparison_path, report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path("data/manufacturer_manifest.csv"))
    parser.add_argument("--pdf-dir", type=Path, default=Path("data/raw/manufacturers"))
    parser.add_argument("--gold", type=Path, default=Path("data/validation/gold_configurations.csv"))
    parser.add_argument("--output", type=Path, default=Path("data/validation/extraction_pilot"))
    args = parser.parse_args(argv)
    try:
        report = run(args.manifest, args.pdf_dir, args.gold, args.output)
    except (OSError, ValueError, KeyError, csv.Error) as exc:
        parser.exit(1, f"Pilot comparison failed: {exc}\n")
    print(f"Parsed {report['documents_parsed']} PDFs and {report['pages_parsed']} pages; "
          f"compared {report['candidate_rows']} candidates with {report['reference_rows']} reference rows.")
    return int(bool(report["processing_failures"]))


if __name__ == "__main__":
    raise SystemExit(main())
