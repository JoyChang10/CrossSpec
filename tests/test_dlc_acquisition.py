import csv
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

from openpyxl import Workbook
import pytest

from src.ingestion.dlc_acquisition import ImportFailure, consolidate


@pytest.fixture
def paths(tmp_path):
    input_dir = tmp_path / "synthetic_inputs"
    input_dir.mkdir()
    return input_dir, tmp_path / "synthetic_outputs" / "products.csv"


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def make_workbook(*sheets):
    workbook = Workbook()
    workbook.remove(workbook.active)
    for title, rows in sheets:
        sheet = workbook.create_sheet(title)
        for row in rows:
            sheet.append(row)
    return workbook


def test_cli_consolidates_csv_and_xlsx_with_provenance(paths):
    input_dir, output = paths
    first = input_dir / "01.csv"
    first.write_text(
        ' Model ,Configuration,Parent,Note\n0007,A,001,"line one\nline two"\n0008,A,,NA\n',
        encoding="utf-8-sig",
        newline="\n",
    )
    second = input_dir / "02.xlsx"
    workbook = make_workbook(
        ("Synthetic", [
            ["Configuration", "Model", "Parent", "Note", "Watts"],
            ["A", 7, "001", "line one\nline two", None],
            ["B", "0007", "001", None, 42],
            ["A", "0007", "002", "conflicting source", 40],
        ]),
    )
    workbook.active["B2"].number_format = "0000"
    workbook.save(second)
    third = input_dir / "03.CSV"
    third.write_text("Model,Configuration,Note\n0008,A,NA\n0009,A, café \n", encoding="utf-16")
    sources = {path.name: sha256(path.read_bytes()).hexdigest() for path in input_dir.iterdir()}

    command = [sys.executable, "-m", "src.ingestion.dlc_acquisition", "--input-dir", str(input_dir),
               "--output", str(output), "--id-column", "Model", "--id-column", "Configuration"]
    run = subprocess.run(command, cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    assert "Imported 7 source records into 5 rows; removed 2 exact duplicates." in run.stdout
    rows = read_csv(output)
    assert list(rows[0]) == ["Model", "Configuration", "Parent", "Note", "Watts"]
    assert [row["Model"] for row in rows] == ["0007", "0008", "0007", "0007", "0009"]
    assert [row["Configuration"] for row in rows] == ["A", "A", "B", "A", "A"]
    assert [row["Parent"] for row in rows] == ["001", "", "001", "002", ""]
    assert [row["Note"] for row in rows] == ["line one\nline two", "NA", "", "conflicting source", " café "]
    assert [row["Watts"] for row in rows] == ["", "", "42", "40", ""]

    provenance = read_csv(output.with_suffix(".provenance.csv"))
    assert [(r["output_row"], r["source_file"], r["source_sheet"], r["source_row"]) for r in provenance] == [
        ("1", "01.csv", "", "2"), ("2", "01.csv", "", "4"),
        ("1", "02.xlsx", "Synthetic", "2"), ("3", "02.xlsx", "Synthetic", "3"),
        ("4", "02.xlsx", "Synthetic", "4"), ("2", "03.CSV", "", "2"), ("5", "03.CSV", "", "3"),
    ]
    manifest = read_csv(output.with_suffix(".manifest.csv"))
    assert [(r["filename"], r["records"], r["encoding"]) for r in manifest] == [
        ("01.csv", "2", "utf-8-sig"), ("02.xlsx", "3", ""), ("03.CSV", "2", "utf-16"),
    ]
    assert {r["filename"]: r["sha256"] for r in manifest} == sources
    summary = json.loads(output.with_suffix(".summary.json").read_text(encoding="utf-8"))
    assert summary["status"] == "success"
    assert summary["files_processed"] == 3 and summary["files_rejected"] == 0
    assert summary["input_records"] - summary["exact_duplicates"] == summary["output_records"] == 5
    assert summary["missing_percent"]["Watts"] == 60
    assert summary["potential_duplicates"]["groups"] == [[1, 4]]

    expected = {path.name: path.read_bytes() for path in output.parent.iterdir()}
    assert subprocess.run(command, capture_output=True).returncode == 0
    assert {path.name: path.read_bytes() for path in output.parent.iterdir()} == expected
    assert {path.name: sha256(path.read_bytes()).hexdigest() for path in input_dir.iterdir()} == sources


@pytest.mark.parametrize(("filename", "content", "message"), [
    ("bad.csv", b"Model,Note\n0007\n", "expected 2"),
    ("bad.csv", b'Model,Note\n0007,"unfinished\n', "invalid CSV syntax"),
    ("bad.csv", b"Model, Model \n0007,0008\n", "duplicate column names"),
    ("bad.csv", b"Model\n\xff\n", "cannot decode CSV"),
    ("bad.xlsx", b"not a workbook", "invalid or unreadable XLSX"),
    ("bad.xls", b"unsupported type", "unsupported input extension"),
])
def test_rejected_input_cannot_publish_partial_results(paths, filename, content, message):
    input_dir, output = paths
    (input_dir / "good.csv").write_bytes(b"Model\n0001\n")
    (input_dir / filename).write_bytes(content)
    with pytest.raises(ImportFailure, match=message):
        consolidate(input_dir, output)
    assert not output.exists()
    assert not output.with_suffix(".provenance.csv").exists()
    summary = json.loads(output.with_suffix(".summary.json").read_text(encoding="utf-8"))
    assert (summary["status"], summary["files_rejected"], summary["output_records"]) == ("failed", 1, 0)
    assert summary["files"][0]["sha256"] == sha256(content).hexdigest()


def test_empty_input_fails(paths):
    input_dir, output = paths
    (input_dir / ".gitkeep").touch()
    with pytest.raises(ImportFailure, match="no CSV/XLSX data records"):
        consolidate(input_dir, output)
    assert not output.exists()


def test_ambiguous_workbook_and_explicit_sheet(paths):
    input_dir, output = paths
    path = input_dir / "many.xlsx"
    make_workbook(("Notes", [["Notes"], ["ignore"]]), ("Data", [["Model"], ["0001"]])).save(path)
    with pytest.raises(ImportFailure, match="ambiguous Excel workbook"):
        consolidate(input_dir, output)
    assert consolidate(input_dir, output, sheet="Data")["output_records"] == 1
    assert read_csv(output) == [{"Model": "0001"}]


def test_failed_rerun_preserves_files_and_marks_failure(paths):
    input_dir, output = paths
    (input_dir / "good.csv").write_bytes(b"Model\n0001\n")
    consolidate(input_dir, output)
    previous = output.read_bytes()
    (input_dir / "bad.csv").write_bytes(b"Model\n0002,extra\n")
    with pytest.raises(ImportFailure):
        consolidate(input_dir, output)
    assert output.read_bytes() == previous
    assert json.loads(output.with_suffix(".summary.json").read_text())["status"] == "failed"


def test_import_cannot_overwrite_raw_files_or_share_output_lock(paths):
    input_dir, output = paths
    source = input_dir / "good.csv"
    content = b"Model\n0001\n"
    source.write_bytes(content)
    with pytest.raises(ImportFailure, match="outside the input directory"):
        consolidate(input_dir, source)
    output.parent.mkdir()
    lock = output.with_suffix(".import.lock")
    lock.touch()
    with pytest.raises(ImportFailure, match="output is locked"):
        consolidate(input_dir, output)
    assert source.read_bytes() == content
    assert lock.exists()
    assert not output.exists()


def test_csv_preserves_distinct_headers_and_carriage_returns(paths):
    input_dir, output = paths
    export = input_dir / "legacy.csv"
    export.write_bytes('Model,model,Note\r\n0001,0002,"café\rsecond line"\r\n'.encode("cp1252"))
    consolidate(input_dir, output, encoding="cp1252")
    assert read_csv(output) == [{"Model": "0001", "model": "0002", "Note": "café\rsecond line"}]


def test_unsupported_excel_formula_is_reported(paths):
    input_dir, output = paths
    make_workbook(("Data", [["Model"], ["=1+1"]])).save(input_dir / "formula.xlsx")
    with pytest.raises(ImportFailure, match=r"unsupported at A2 \(Model\)"):
        consolidate(input_dir, output)
    assert not output.exists()
