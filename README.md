# CrossSpec

CrossSpec is a Python portfolio prototype for finding commercial recessed 2 × 4 ft LED troffers across manufacturers. The planned search will check mandatory specifications against documented product configurations and link candidates to their source evidence. It supports research and comparison. Engineering approval is outside the project scope.

## Current status

CrossSpec has a private GitHub repository, a reproducible Python environment, and an optional local importer for authorized DLC SSL QPL exports. The importer has passed synthetic tests and a local run on authorized Excel exports. The manufacturer catalog, extraction pipeline, and search are planned. Keep source PDFs and restricted data local under `data/`. Only explicitly cleared files may be included in Git.

## Setup and test

Run the commands from the repository root. If you need a local copy, clone the private repository using `git clone https://github.com/JoyChang10/CrossSpec.git` and enter the `CrossSpec` directory. Windows setup was tested with Python 3.13.9. The PDF dependency uses the upstream PyMuPDF Lite distribution, which exposes `pymupdf` for core PDF operations and keeps the environment free of the ONNX layout runtime.

### Windows PowerShell

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest
```

### macOS or Linux

```sh
python3 --version
python3 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
./.venv/bin/python -m pip check
./.venv/bin/python -m pytest
```

## Optional DLC import

DLC is an optional source for private validation. The owner confirmed authorization for local inspection and consolidation of the five Excel exports in this batch. The scope is recorded in local `data/source_permissions.csv`. API mode is deferred. For future authorized downloads, the owner can sign in to MyDLC, open the SSL QPL, and manually export a search filtered to indoor troffers and 2 × 4 ft where supported. Save original CSV or XLSX files in `data/raw/dlc/` and record the applied filters, export date, and observed limits in the local permissions record. [DLC Terms of Use](https://designlights.org/terms-of-use/) · [DLC manual export guide](https://designlights.org/resources/reports/how-to-save-and-download-searches-from-the-qpl/)

From the repository root, run the command with the virtual environment's Python. The input directory should contain only the exports. Use a separate input and output directory for synthetic experiments.

```sh
python -m src.ingestion.dlc_acquisition --input-dir data/raw/dlc --output data/processed/dlc/dlc_products.csv
python -m pytest tests/test_dlc_acquisition.py
```

- CSV input is comma-delimited, with UTF-8 as the default and BOM detection for UTF-8, UTF-16, and UTF-32. Use `--csv-encoding` for a known legacy encoding. XLSX input requires a single worksheet or an exact `--sheet` name shared by the Excel inputs. The importer preserves text identifiers and simple zero-padded Excel integers. It rejects formulas, error cells, and unsupported numeric formats with a cell locator.
- Unique headers align by case-sensitive name after trimming surrounding whitespace. Repeated labels previously caused the entire batch to fail. Now each repeated column receives a unique name based on its one-based position and the ordered, trimmed header layout. Files with the same layout align consistently. Repeated labels in different layouts remain separate because their meanings cannot be inferred safely. The importer supports a single header row.
- Empty and absent cells both count as missing. The importer preserves literal `NA` and value whitespace. It removes exact duplicates only and keeps every source row in the provenance file. Repeat `--id-column` with confirmed normalized headers to report possible duplicate IDs without merging their rows. The importer applies no category filter.
- The output CSV is accompanied by `.manifest.csv` with input hashes and counts, `.provenance.csv` with source row or sheet references, and `.summary.json` with run status, counts, columns, and missingness. Use the output only when the summary shows `success`. A rejected input fails the batch and the summary identifies the rejected file. Existing output files can remain after a failed rerun.

The manifest and summary include the original label, one-based position, trimmed label, and normalized name for every source column. The local run verified all source rows and values through provenance, checked identifiers and counts, and confirmed the original workbook hashes were unchanged. Detailed header findings and validation totals are in `data/processed/dlc/header_inspection.summary.json` and `data/processed/dlc/validation.summary.json`.

The [project plan](docs/PROJECT_PLAN.md) defines the scope. The [progress log](docs/PROGRESS.md) records setup and validation results.
