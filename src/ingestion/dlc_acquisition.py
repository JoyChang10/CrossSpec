"""Consolidate authorized, locally supplied DLC exports."""

import argparse
import codecs
from collections import Counter
import csv
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time, timedelta
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
import pandas as pd


DEFAULT_INPUT = Path("data/raw/dlc")
DEFAULT_OUTPUT = Path("data/processed/dlc/dlc_products.csv")
HEADER_NAMESPACE = "__dlc_column__:"


class ImportFailure(ValueError):
    """An input or output condition prevents a successful import."""


@dataclass
class Source:
    filename: str
    sha256: str = ""
    status: str = "rejected"
    records: int = 0
    columns: list[str] = field(default_factory=list)
    header_mapping: list[dict] = field(default_factory=list)
    encoding: str = ""
    sheet: str = ""
    error: str = ""


def set_headers(source, values):
    # Surrounding whitespace is the only equivalence rule. Keep case and punctuation.
    if not values or any(not isinstance(value, str) or not value.strip() for value in values):
        raise ImportFailure("header requires nonempty text in every column")
    headers = [value.strip() for value in values]
    counts = Counter(headers)
    layout = sha256(json.dumps(headers, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()
    for position, (original, trimmed) in enumerate(zip(values, headers, strict=True), start=1):
        if counts[trimmed] > 1:
            # A matching layout and position are needed to align indistinguishable labels.
            name = f"{HEADER_NAMESPACE}repeat:{layout}:{position}:{trimmed}"
        elif trimmed.startswith(HEADER_NAMESPACE):
            name = f"{HEADER_NAMESPACE}literal:{trimmed}"
        else:
            name = trimmed
        source.columns.append(name)
        source.header_mapping.append({"position": position, "original": original, "trimmed": trimmed, "normalized": name})


def read_csv(data, source, fallback_encoding):
    encoding = fallback_encoding or "utf-8"
    if data.startswith(codecs.BOM_UTF8):
        encoding = "utf-8-sig"
    elif data.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        encoding = "utf-32"
    elif data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        encoding = "utf-16"
    source.encoding = encoding
    try:
        content = data.decode(encoding)
    except UnicodeError as exc:
        raise ImportFailure(f"cannot decode CSV as {encoding}; confirm the export encoding") from exc
    if "\x00" in content:
        raise ImportFailure("CSV contains NUL characters; confirm the export encoding")

    reader = csv.reader(StringIO(content, newline=""), strict=True)
    try:
        set_headers(source, next(reader, []))
        while True:
            line = reader.line_num + 1
            values = next(reader, None)
            if values is None:
                break
            if not values:
                continue
            if len(values) != len(source.columns):
                raise ImportFailure(f"CSV line {line} has {len(values)} fields; expected {len(source.columns)}")
            if any(values):
                yield line, values
    except csv.Error as exc:
        raise ImportFailure(f"invalid CSV syntax at line {reader.line_num}: {exc}") from exc


def excel_text(cell, column):
    value = cell.value
    if value is None or isinstance(value, str) and cell.data_type not in {"e", "f"}:
        return "" if value is None else value
    if cell.data_type in {"e", "f"}:
        raise ImportFailure(f"Excel formulas and error cells are unsupported at {cell.coordinate} ({column})")
    if isinstance(value, (date, datetime, time)):
        return value.isoformat()
    if isinstance(value, (bool, timedelta)):
        return str(value)
    if isinstance(value, (int, float)):
        number_format = cell.number_format
        if number_format in {"General", "@"}:
            return str(value)
        if re.fullmatch(r"0+", number_format) and int(value) == value:
            sign = "-" if value < 0 else ""
            return sign + str(abs(int(value))).zfill(len(number_format))
    raise ImportFailure(f"unsupported Excel cell type or numeric format at {cell.coordinate} ({column})")


def read_xlsx(data, source, sheet_name):
    try:
        workbook = load_workbook(BytesIO(data), read_only=True, data_only=False)
        try:
            sheets = {sheet.title: sheet for sheet in workbook.worksheets}
            if sheet_name is None and len(sheets) == 1:
                sheet_name = next(iter(sheets))
            if sheet_name is None:
                raise ImportFailure("ambiguous Excel workbook; use --sheet to select a worksheet")
            if sheet_name not in sheets:
                raise ImportFailure(f"worksheet {sheet_name!r} is absent from the workbook")
            source.sheet = sheet_name
            sheet = sheets[sheet_name]
            sheet.reset_dimensions()  # Some spreadsheet writers underestimate the used range.
            rows = sheet.iter_rows()
            header = list(next(rows, ()))
            while header and header[-1].value is None:
                header.pop()
            if any(cell.data_type in {"e", "f"} for cell in header):
                raise ImportFailure("Excel header contains a formula or error cell")
            set_headers(source, [cell.value for cell in header])
            width = len(source.columns)
            for row_number, row in enumerate(rows, start=2):
                if any(cell.value is not None for cell in row[width:]):
                    raise ImportFailure(f"Excel row {row_number} has data outside the header")
                values = [excel_text(cell, column) for cell, column in zip(row, source.columns)]
                values.extend([""] * (width - len(values)))
                if any(values):
                    yield row_number, values
        finally:
            workbook.close()
    except (BadZipFile, InvalidFileException, ParseError, SyntaxError, KeyError, ValueError, OSError) as exc:
        if isinstance(exc, ImportFailure):
            raise
        raise ImportFailure(f"invalid or unreadable XLSX ({type(exc).__name__})") from exc


def read_source(path, source, sheet, encoding):
    if path.is_symlink() or not path.is_file():
        raise ImportFailure("input must be a regular file; symbolic links and directories are unsupported")
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise ImportFailure(f"cannot read input ({exc.strerror})") from exc
    source.sha256 = sha256(data).hexdigest()
    match path.suffix.lower():
        case ".csv":
            rows = read_csv(data, source, encoding)
        case ".xlsx":
            rows = read_xlsx(data, source, sheet)
        case _:
            raise ImportFailure(f"unsupported input extension {path.suffix or '(none)'}; expected CSV or XLSX")
    records = []
    for row_number, values in rows:
        source.records += 1
        records.append((row_number, dict(zip(source.columns, values))))
    source.status = "processed"
    return records


def find_potential_duplicates(catalog, id_columns):
    if not id_columns:
        return {"status": "skipped; no confirmed identifier columns supplied", "columns": [], "groups": []}
    if unknown := [column for column in id_columns if column not in catalog.columns]:
        raise ImportFailure(f"unknown identifier columns: {', '.join(unknown)}")
    grouped = {}
    for output_row, values in enumerate(catalog[id_columns].itertuples(index=False, name=None), start=1):
        if all(values):
            grouped.setdefault(values, []).append(output_row)
    return {
        "status": "checked",
        "columns": id_columns,
        "groups": [rows for rows in grouped.values() if len(rows) > 1],
    }


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def publish_import(input_dir, output, temporary, *, sheet, encoding, id_columns):
    summary_path = output.with_suffix(".summary.json")
    manifest_path = output.with_suffix(".manifest.csv")
    provenance_path = output.with_suffix(".provenance.csv")
    summary = {"status": "failed", "files": [], "errors": []}
    records = []
    rows_by_value = {}
    provenance = []
    columns = {}
    source_paths = sorted(
        (path for path in input_dir.iterdir() if path.name != ".gitkeep"),
        key=lambda path: (path.name.casefold(), path.name),
    )
    for path in source_paths:
        source = Source(path.name)
        try:
            rows = read_source(path, source, sheet, encoding)
        except ImportFailure as exc:
            source.error = str(exc)
        else:
            columns.update(dict.fromkeys(source.columns))
            for row_number, row in rows:
                key = frozenset((column, value) for column, value in row.items() if value != "")
                if key not in rows_by_value:
                    records.append(row)
                    rows_by_value[key] = len(records)
                provenance.append((rows_by_value[key], source.filename, source.sheet, row_number))
        summary["files"].append(asdict(source))

    try:
        summary["files_processed"] = sum(source["status"] == "processed" for source in summary["files"])
        summary["files_rejected"] = len(summary["files"]) - summary["files_processed"]
        summary["input_records"] = len(provenance)
        summary["output_records"] = 0
        if summary["files_rejected"]:
            raise ImportFailure("one or more input files were rejected")
        if not provenance:
            raise ImportFailure("no CSV/XLSX data records found")

        catalog = pd.DataFrame.from_records(records, columns=list(columns)).fillna("")
        summary.update(
            columns=list(columns),
            missing_percent={column: round(float(percent), 6) for column, percent in catalog.eq("").mean().mul(100).items()},
            potential_duplicates=find_potential_duplicates(catalog, id_columns),
            exact_duplicates=len(provenance) - len(catalog),
            filtered_records=0,
            assumptions=[
                "Unique headers align by case-sensitive name after trimming surrounding whitespace.",
                "Repeated headers align only by position in the same ordered, trimmed header layout.",
                "Empty cells and absent columns compare as missing; whitespace and literal NA are retained.",
                "Output row indexes are one-based data records; CSV source rows are physical starting lines.",
            ],
        )
        frames = {
            output: catalog,
            manifest_path: pd.DataFrame(summary["files"]).assign(
                columns=lambda frame: frame["columns"].map(lambda names: json.dumps(names, ensure_ascii=False)),
                header_mapping=lambda frame: frame["header_mapping"].map(lambda mapping: json.dumps(mapping, ensure_ascii=False)),
            ),
            provenance_path: pd.DataFrame(provenance, columns=["output_row", "source_file", "source_sheet", "source_row"]),
        }
        for destination, frame in frames.items():
            frame.to_csv(temporary / destination.name, index=False, encoding="utf-8", lineterminator="\r\n")
        staged_summary = temporary / summary_path.name
        # Invalidate the old success marker before replacing any of its companion files.
        write_json(staged_summary, {"status": "publishing"})
        staged_summary.replace(summary_path)
        for destination in frames:
            (temporary / destination.name).replace(destination)
        summary.update(status="success", output_records=len(catalog))
        write_json(staged_summary, summary)
        staged_summary.replace(summary_path)
        return summary
    except (ImportFailure, OSError) as exc:
        summary.update(status="failed", output_records=0, errors=[str(exc)])
        staged_summary = temporary / summary_path.name
        write_json(staged_summary, summary)
        staged_summary.replace(summary_path)
        details = [f"{source['filename']}: {source['error']}" for source in summary["files"] if source["error"]]
        raise ImportFailure("; ".join([str(exc), *details])) from exc


def consolidate(input_dir, output, *, sheet=None, encoding=None, id_columns=()):
    input_dir = input_dir.resolve(strict=True)
    if not input_dir.is_dir():
        raise ImportFailure("input path is not a directory")
    output = output.parent.resolve() / output.name
    if output.suffix != ".csv" or output.is_relative_to(input_dir):
        raise ImportFailure("output must be a CSV outside the input directory")
    if output.stem.lower().endswith((".manifest", ".provenance")):
        raise ImportFailure("output name uses a suffix reserved for import companion files")
    output.parent.mkdir(parents=True, exist_ok=True)
    lock = output.with_suffix(".import.lock")
    try:
        with lock.open("x", encoding="utf-8"):
            pass
    except FileExistsError as exc:
        raise ImportFailure(f"output is locked by an import ({lock.name})") from exc
    try:
        with TemporaryDirectory(prefix=".dlc-import-", dir=output.parent) as directory:
            return publish_import(input_dir, output, Path(directory), sheet=sheet, encoding=encoding, id_columns=list(id_columns))
    finally:
        lock.unlink()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--sheet", help="exact worksheet name for all XLSX inputs")
    parser.add_argument("--csv-encoding", choices=("utf-8", "utf-16-le", "utf-16-be", "cp1252", "latin-1"), help="encoding for CSVs without a BOM")
    parser.add_argument("--id-column", action="append", default=[], help="confirmed identifier column; repeat for a composite ID")
    args = parser.parse_args(argv)
    try:
        summary = consolidate(args.input_dir, args.output, sheet=args.sheet, encoding=args.csv_encoding, id_columns=args.id_column)
    except (ImportFailure, OSError) as exc:
        parser.exit(1, f"Import failed: {exc}\n")
    print(f"Imported {summary['input_records']} source records into {summary['output_records']} rows; "
          f"removed {summary['exact_duplicates']} exact duplicates.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
