from hashlib import sha256
import json

import pymupdf
import pytest

from src.extraction.pdf_parser import PDF, Page, Table, parse_pdf
from src.extraction.specification_extractor import FIELDS, achieva, compare, observation, tcp


def test_pdf_parser_preserves_pages_and_table_locator(tmp_path):
    path = tmp_path / "synthetic.pdf"
    with pymupdf.open() as document:
        page = document.new_page()
        for x in (40, 100, 165):
            page.draw_line((x, 40), (x, 90))
        for y in (40, 65, 90):
            page.draw_line((40, y), (165, y))
        for point, value in [((45, 55), "Lamp"), ((105, 55), "Watts"), ((45, 80), "Demo"), ((105, 80), "30")]:
            page.insert_text(point, value)
        document.new_page()
        document.save(path)
    digest = sha256(path.read_bytes()).hexdigest()
    result = parse_pdf(path, "synthetic", digest)
    assert result.document_id == "synthetic" and "Demo" in result.page(1).text
    table, = result.page(1).tables
    assert table.number == 1 and table.bounds == (40, 40, 165, 90)
    assert table.rows == [["Lamp", "Watts"], ["Demo", "30"]]
    assert result.issues == [{"page": 2, "code": "empty_text", "detail": "No text layer extracted"}]
    with pytest.raises(ValueError, match="checksum"):
        parse_pdf(path, "synthetic", "wrong")


def test_achieva_merged_cells_do_not_generate_or_relabel_settings():
    table = Table(1, (), [
        ["Size", "Catalog Number", "Pack", "Lumen Setting", "CCT", "CRI (Min)", "Delivered Nominal Lumens", "Watts"],
        [None] * 8,
        ["2x4", "DEMO-24", "Single", "Low", "3500K", "80", "1000", "10"],
        [None, None, None, None, "4000K", "80", "1100", "11"],
        [None, None, None, "High", "3500K", "80", "2000", "20"],
        [None, None, None, None, "3500K", "80", "2100", "21"],
        ["2x2", "DEMO-22", "Single", "High", "5000K", "80", "3000", "30"],
    ])
    pdf = PDF("synthetic", [Page(1, "", []), Page(2, "", [table])], [])
    rows, issues = achieva(pdf, "DEMO-24")
    assert [row[0] for row in rows] == ["achieva:low:3500", "achieva:low:4000"]
    assert rows[1][2]["watts"]["value"] == "11"
    assert issues[0]["code"] == "repeated_setting"
    assert len(issues[0]["locators"]) == 2


def test_tcp_requires_matched_pair_counts_and_keeps_cct_unknown():
    table = Table(3, (), [
        ["Catalog Ordering Matrix\nExample: DEMO-24"],
        ["FAMILY", "SIZE", "VOLTAGE", "DIMMING", "WATTAGE1,2"],
        ["TRV", "4 = 2’ x 4’", "U = 120V-277V", "ZD = 0-10V", "SW3 = 10W/20W/30W/40W\n(100L/200L/300L/400L)", "3500K/4000K/5000K"],
    ])
    pages = [Page(i, "", []) for i in range(1, 9)]
    pages[6].tables.append(table)
    pdf = PDF("synthetic", pages, [])
    rows, _ = tcp(pdf, "DEMO-24")
    assert [(row[2]["watts"]["value"], row[2]["lumens"]["value"]) for row in rows] == [
        ("10", "100"), ("20", "200"), ("30", "300"), ("40", "400")]
    assert not any("cct_k" in row[2] for row in rows)
    table.rows[2][4] = "SW3 = 10W/20W/30W/40W\n(100L/200L/300L)"
    with pytest.raises(ValueError, match="step count"):
        tcp(pdf, "DEMO-24")


def test_comparison_separates_missing_incorrect_and_unknown_fields():
    source = {"configuration_id": "test:1", "document_id": "test", "source_url": "https://example.test/spec", "kind": "fixed_sku"}
    gold_attributes = {**dict.fromkeys(FIELDS, ""), "watts": "30", "lumens": "5000", "manufacturer": "Demo"}
    evidence = {field: observation(value, value, 1, "row 1") for field, value in gold_attributes.items() if value}
    gold = {**source, **gold_attributes, "evidence_json": json.dumps(evidence), "review_status": "pending_owner_review"}
    attributes = dict.fromkeys(FIELDS)
    attributes.update(watts=observation("31", "31 W", 1, "row 1"), manufacturer=evidence["manufacturer"],
                      cct_k=observation("4000", "4000 K", 1, "row 1"))
    report = compare([gold], [{**source, "attributes": attributes}], {"test": 1})
    assert report["by_attribute"]["watts"]["incorrect"] == 1
    assert report["by_attribute"]["lumens"]["missing"] == 1
    assert report["by_attribute"]["manufacturer"]["correct"] == 1
    assert report["by_attribute"]["cct_k"]["predictions_on_unknown"] == 1
    assert report["reference_review_status"] == {"pending_owner_review": 1}
