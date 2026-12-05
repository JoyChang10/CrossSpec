import csv
import json

import duckdb
import pytest

from src.catalog.build import build, normalize
from src.ingestion.manufacturer_discovery import report as discovery_report


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def fixture(root):
    dlc = root / "dlc"
    pilot = root / "pilot"
    dlc.mkdir()
    pilot.mkdir()
    manifest, gold = root / "manifest.csv", root / "gold.csv"
    mapping = {"fields": {"product_id": "id", "manufacturer": "maker", "model": "model", "subcategory": "cat", "size": "size"},
               "attributes": {"wattage_w": {"reported": "w"}, "cct_k": {"reported_option_field_1": "switch1",
                              "reported_option_field_2": "switch2"}}}
    (dlc / "profiling_mapping.json").write_text(json.dumps(mapping), encoding="utf-8")
    values = dict(maker="Technical Consumer Products", model="M-001", cat="Troffer", size="2x4", w="25", switch1="3000", switch2="4000")
    write_csv(dlc / "dlc_products.csv", [dict(id="0001", **values), {**values, "id": "0002", "size": "2x2", "model": "M-001-X", "w": ""}])
    write_csv(dlc / "dlc_products.manifest.csv", [dict(filename="one.xlsx", status="processed", sha256="a"*64, records=2)])
    write_csv(dlc / "dlc_products.provenance.csv", [dict(source_file="one.xlsx", source_sheet="ssl", source_row=i + 1, output_row=i) for i in (1, 2)])
    write_csv(manifest, [dict(manufacturer="TCP Lighting", family="Demo", model="M-001", url="https://example.test/spec", revision="",
                              filename="file.pdf", sha256="b"*64, document_id="spec", status="included", pages=2, retrieved_at="2026-12-05")])
    write_csv(gold, [dict(configuration_id="step", document_id="spec", review_status="pending_owner_review")])
    values = {"manufacturer": "TCP Lighting", "model": "M-001", "watts": "23", "lumens": "1200", "cri": ">80"}
    candidate = dict(document_id="spec", configuration_id="step", source_url="https://example.test/spec", kind="explicit_pair",
                     attributes={field: dict(value=value, raw=value, page=2, locator="table 1 row 2", qualifier="") for field,value in values.items()})
    for name, data in {"page_evidence.json": [{"document_id": "spec"}], "candidate_configurations.json": [candidate],
                       "extraction_issues.json": []}.items():
        (pilot / name).write_text(json.dumps(data), encoding="utf-8")
    return dlc, manifest, pilot, gold


def test_catalog_keeps_sources_options_partial_pairs_and_uncertainty(tmp_path):
    args = fixture(tmp_path)
    database, report = tmp_path / "catalog.duckdb", tmp_path / "report.json"
    result = build(*args, database, report, expected=2)
    assert result["dlc_source_ids"] == 2
    assert result["links"] == [{"status": "uncertain", "pairs": 1}]
    assert result["conflicts"] == [{"status": "possible_setting_difference", "attribute": "watts", "observations": 1}]
    assert build(*args, database, report, expected=2) == result
    with duckdb.connect(str(database), read_only=True) as db:
        assert db.execute("SELECT dlc_id FROM dlc_listings ORDER BY dlc_id").fetchall() == [("0001",), ("0002",)]
        assert db.execute("SELECT scope FROM candidate_products WHERE source_type='dlc'").fetchall() == [("uncertain",)]
        assert db.execute("SELECT kind, validation_status FROM configurations").fetchall() == [("partial_pair", "provisional")]
        assert db.execute("SELECT count(*) FROM product_options").fetchone() == (4,)
        assert db.execute("SELECT count(*) FROM evidence WHERE attribute IN ('mounting','cct_k') AND configuration_id IS NOT NULL").fetchone() == (0,)
        assert db.execute("SELECT source_row, sheet FROM listing_origins ORDER BY source_row").fetchall() == [(2,"ssl"),(3,"ssl")]
        assert db.execute("SELECT lower_bound, lower_inclusive, upper_bound FROM evidence WHERE attribute='cri'").fetchone() == (80.0, False, None)


def test_confirmation_requires_exact_model_and_keeps_conflicting_observations(tmp_path):
    args = fixture(tmp_path)
    database, report = tmp_path / "catalog.duckdb", tmp_path / "report.json"
    confirmation = [dict(dlc_id="0001", document_id="spec", pilot_configuration_id="step", basis="reviewed synthetic tuple")]
    result = build(*args, database, report, confirmation=confirmation)
    assert result["links"] == [{"status": "confirmed", "pairs": 1}]
    assert result["conflicts"][0]["status"] == "review_required"
    with duckdb.connect(str(database), read_only=True) as db:
        assert db.execute("SELECT normalized FROM evidence WHERE attribute='watts' ORDER BY normalized").fetchall() == [("23",), ("25",)]
    confirmation[0]["dlc_id"] = "0002"
    with pytest.raises(ValueError, match="exact-model"):
        build(*args, database, report, confirmation=confirmation)


def test_normalization_preserves_bounds_and_rejects_bad_values():
    assert normalize("voltage_v", "120–277")[0] == "120-277"
    assert normalize("watts", "0")[0] is None
    assert normalize("cri", "101")[0] is None
    assert normalize("cct_k", "3500/4000/5000")[0] is None
    assert normalize("nominal_size_ft", "2x4 commercial designation")[0] == "2x4"


def test_discovery_treats_decorated_strings_as_possible_family_leads(tmp_path):
    dlc, manifest, _, _ = fixture(tmp_path)
    rules = {"TCP Lighting": {"dlc_names": ["Technical Consumer Products"], "families": {"Demo": {
        "exact_model_anchors": ["M-001"], "possible_model_prefixes": ["M-001-"]}}}}
    result = discovery_report(dlc, manifest, rules)
    assert result["current_distinct_pdfs"] == result["distinct_manufacturer_families"] == 1
    assert result["families"][0]["exact_model_text_ids"] == 1
    assert result["families"][0]["possible_family_prefix_ids"] == 1


def test_bracketed_listing_options_are_uncertain_even_with_a_confirmation(tmp_path):
    args = fixture(tmp_path)
    catalog = args[0] / "dlc_products.csv"
    catalog.write_text(catalog.read_text(encoding="utf-8").replace("M-001,", "M-001[ALL OPTIONS],"), encoding="utf-8")
    database, report = tmp_path / "catalog.duckdb", tmp_path / "report.json"
    assert build(*args, database, report)["links"] == [{"status": "uncertain", "pairs": 1}]
    link = dict(dlc_id="0001", document_id="spec", pilot_configuration_id="step", basis="synthetic review")
    with pytest.raises(ValueError, match="exact-model"):
        build(*args, database, report, confirmation=[link])
