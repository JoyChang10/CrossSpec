# CrossSpec

CrossSpec is a Python portfolio prototype for finding commercial recessed 2 × 4 ft LED troffers across manufacturers. The planned search will check mandatory specifications against documented product configurations and link candidates to their source evidence. It supports research and comparison. Engineering approval is outside the project scope.

## Current status

CrossSpec has a Python workspace, a local DLC importer and profiler for private validation, and an independent six-document manufacturer pilot with a first extraction benchmark. The normalized catalog and search are planned. Raw PDFs, DLC exports, and private reports stay under ignored `data/` paths.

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

DLC is optional and stays within the scope managed by the owner. The existing five manual SSL QPL exports are sufficient for the current private review. For future owner-directed batches, put the original files in `data/raw/dlc/` and record available dates, filters, and observed limits with the import documentation. API mode is deferred. [DLC manual export guide](https://designlights.org/resources/reports/how-to-save-and-download-searches-from-the-qpl/)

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

## DLC coverage review

The local `import_acceptance.summary.json` records reconciliation and the evidence for export metadata. Reproduce the private profile using the reviewed column mapping in `data/processed/dlc/profiling_mapping.json`. The mapping's `fields` name identity and classification columns, `attributes` distinguish tested, reported and selectable fields, and `batches` supplies optional filename-linked filter metadata. The profiler reads the consolidated CSV and provenance and writes `data/processed/dlc/profiling_report.json`.

```sh
python -m src.ingestion.dlc_profiling --mapping data/processed/dlc/profiling_mapping.json
```

The profile reports missingness and denominators, identifier and manufacturer coverage, overlap and reported CCT by batch, and evidence gaps for the planned catalog. A nominal size designation is a size proxy. Family codes and reported settings cannot establish independent product families or verified configurations. Use the results only for optional private, like-for-like comparisons backed by manufacturer evidence.

## Manufacturer pilot

Review an official product page or library entry for the model and scope, then list the original PDF URL in local `data/manufacturer_sources.csv`. The header is `manufacturer,family,model,url,source_url,revision,product_type`. `source_url` identifies the page that links or supports the document. Leave the revision blank when it is unknown. Use `fixed`, `selectable`, `mixed`, or `unknown` for `product_type`.

```sh
python -m src.ingestion.manufacturer_acquisition
```

The downloader verifies the HTTP response, readable PDF structure, and scope and model evidence. It stores originals by checksum in `data/raw/manufacturers/`, records source references and revision history in `data/manufacturer_manifest.csv`, and writes `data/processed/manufacturer_collection.summary.json`. Reruns check local hashes and reuse verified copies. Use `--refresh` to check the explicit URLs for revised bytes. The status is nonzero if any listed source fails. Rejected attempts remain in the manifest, and denied sources can be replaced with independently verified manufacturer documents.

After pilot validation, expand by enumerating distinct 2 × 4 ft families from manufacturer category and specification libraries, then review model and revision evidence before downloading. Use distributor catalogs only to find manufacturer leads. [Cooper MarketPro](https://www.cooperlighting.com/content/dam/cooper-lighting/resources/programs/marketpro/pdfs/marketpro-panels-troffers-catalog.pdf) · [TCP troffer category](https://www.tcpi.com/product-category/led-luminaires/volumetric-troffers/) · [TCP spec sheets](https://www.tcpi.com/tcp-distributor-hub/spec-sheets/) · [MaxLite ArcMax](https://www.maxlite.com/products/arcmax-troffer-selectable-controls-ready-g2/)

## Specification extraction pilot

With the local manufacturer manifest, original PDFs, and manually transcribed `data/validation/gold_configurations.csv` in place, run:

```sh
python -m src.extraction.specification_extractor
python -m pytest tests/test_extraction_pilot.py
```

PyMuPDF captures page text and pdfplumber captures tables with one-based page, table and row locators. The pilot maps four reviewed layouts to configuration candidates, retaining raw text, normalized values and qualifiers for populated observations. PDF pages without a reviewed template still appear in the raw evidence. The extractor leaves unmapped attributes null and withholds contradictory settings. Independent CCT options are kept separate from documented watt–lumen pairs.

The local `data/validation/extraction_pilot/` folder contains page evidence, candidates, extraction issues, the comparison report, visual inspection notes, and the separate manual correction log. The comparison distinguishes missing predictions from incorrect values and unknown reference fields. The reference set is pending independent owner review. The benchmark measures these pilot layouts and will need new documents to establish performance on unseen layouts.

The [project plan](docs/PROJECT_PLAN.md) defines the scope. The [progress log](docs/PROGRESS.md) records setup and validation results.
