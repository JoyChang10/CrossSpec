import csv

import pytest

from src.ingestion.dlc_profiling import profile


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        csv.writer(stream).writerows(rows)


@pytest.fixture
def data(tmp_path):
    catalog, provenance = tmp_path / "catalog.csv", tmp_path / "provenance.csv"
    write_csv(catalog, [
        ["ID", "Maker", "SKU", "Family", "Nominal CCT", "Reported W", "Tested W"],
        ["001", "A", "0001", "F", "3000", "30", ""],
        ["001", "A", "0002", "F", "4000 K", "35", "34.9"],
        ["002", "B", "0001", "F", "invalid", "unknown", ""]])
    write_csv(provenance, [
        ["source_file", "source_sheet", "source_row", "output_row"],
        ["one.xlsx", "QPL", 2, 1], ["two.xlsx", "QPL", 2, 2], ["two.xlsx", "QPL", 3, 3]])
    mapping = {
        "fields": {"product_id": "ID", "manufacturer": "Maker", "model": "SKU", "family_code": "Family",
                   "reported_cct": "Nominal CCT", "reported_watts": "Reported W"},
        "attributes": {"wattage_w": {"tested": "Tested W", "reported": "Reported W"}, "mounting": {}},
        "numeric_roles": ["reported_cct", "reported_watts"], "reported_search_results": 3,
        "batches": {"one.xlsx": {"cct_band_kelvin": [2700, 3500]}, "two.xlsx": {"cct_band_kelvin": [4500, 5000]}},
    }
    return catalog, provenance, mapping


def test_reconciles_identity_overlap_and_reports_field_coverage(data):
    catalog, provenance, mapping = data
    original = catalog.read_bytes()
    report = profile(catalog, provenance, mapping)
    assert report == profile(catalog, provenance, mapping)
    assert catalog.read_bytes() == original
    assert (report["rows"], report["columns"], report["unique_ids_minus_reference"]) == (3, 7, -1)
    identity = report["identity"]
    assert (identity["unique_product_ids"], identity["repeated_product_ids"], identity["ids_with_differing_records"]) == (2, 1, 1)
    assert identity["manufacturer_family_code_pairs"] == 2
    assert report["parse_failures"]["reported_cct"]["invalid_nonempty"] == 1
    assert report["parse_failures"]["reported_watts"]["invalid_nonempty"] == 1
    assert report["planned_schema_evidence"]["wattage_w"]["sources"]["tested"]["missing"] == 2
    assert report["planned_schema_evidence"]["mounting"]["rows_with_any_value"] == 0
    assert report["by_export"]["ids_in_multiple_files"] == 1
    assert report["by_export"]["files"]["two.xlsx"]["outside_filename_cct_band"] == 1


def test_rejects_missing_provenance_and_unknown_mapping(data):
    catalog, provenance, mapping = data
    with provenance.open(encoding="utf-8") as stream:
        lines = stream.readlines()
    provenance.write_text("".join(lines[:-1]), encoding="utf-8")
    with pytest.raises(ValueError, match="does not cover every consolidated row"):
        profile(catalog, provenance, mapping)
    mapping["fields"]["model"] = "Unknown model column"
    with pytest.raises(ValueError, match="mapped columns are absent"):
        profile(catalog, provenance, mapping)


def test_rejects_malformed_cct_band(data):
    catalog, provenance, mapping = data
    mapping["batches"]["one.xlsx"]["cct_band_kelvin"] = [3500, 2700]
    with pytest.raises(ValueError, match="two ordered positive integers"):
        profile(catalog, provenance, mapping)
