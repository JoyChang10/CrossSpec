# CrossSpec

CrossSpec is a Python portfolio prototype for finding commercial recessed 2 × 4 ft LED troffers across manufacturers. The planned search will check mandatory specifications against documented product configurations and link candidates to their source evidence. It supports research and comparison. Engineering approval is outside the project scope.

## Current status

CrossSpec now uses a DLC-first catalog with manufacturer evidence. The owner approved public prototype use of DLC and H.E. Williams data. The local DuckDB catalog links source records to evidence and includes the provisional six-document extraction pilot. The collection archive also contains newly acquired Williams sheets. Matching, search and extraction of the new sheets are later tasks. Raw inputs and generated artifacts stay under ignored `data/` paths.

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

## DLC import

DLC is the primary structured input. The current build reuses the existing five manual SSL QPL exports and their consolidated outputs. For future owner-directed batches, put the original files in `data/raw/dlc/` and record available dates, filters, and observed limits. API mode is deferred. [DLC manual export guide](https://designlights.org/resources/reports/how-to-save-and-download-searches-from-the-qpl/)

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

The profile reports missingness, identifier and manufacturer coverage, overlap and reported CCT by batch. The nominal size designation is a size proxy. Family codes and reported settings cannot establish independent product families or verified configurations.

## Manufacturer discovery and collection

Review an official product page or library entry for the model and scope, then list the original PDF URL in local `data/manufacturer_sources.csv`. The header is `manufacturer,family,model,url,source_url,revision,product_type`. The `model` value can be a clearly documented family anchor for a family ordering sheet. Only explicit SKU anchors count as model coverage in the discovery report. Use `fixed`, `selectable`, `mixed`, or `unknown` for `product_type`.

```sh
python -m src.ingestion.manufacturer_acquisition
python -m src.ingestion.manufacturer_discovery --rules data/manufacturer_discovery_rules.json
```

The downloader verifies the HTTP response, readable PDF structure, and scope and model evidence. It stores originals by checksum in `data/raw/manufacturers/`, records source references and revision history in `data/manufacturer_manifest.csv`, and writes `data/processed/manufacturer_collection.summary.json`. Reruns check local hashes and reuse verified copies. Use `--refresh` to check the explicit URLs for revised bytes. The status is nonzero if any listed source fails. Rejected attempts remain in the manifest, and denied sources can be replaced with independently verified manufacturer documents.

Task 1.7 prioritized Williams 2 × 4 ft LED grid and flange troffers, including the January 19, 2026 revision of 50 LED Static Troffer. The discovery report uses explicit manufacturer aliases, known full model anchors and optional family prefixes. Exact model hits and possible family leads remain separate from confirmed configuration identity. Pending sources are listed separately from collected PDFs. [Williams troffer directory](https://hew.com/products/indoor/troffers) · [50 LED Static Troffer](https://hew.com/products/50)

## Specification extraction pilot

With the local manufacturer manifest, original PDFs, and manually transcribed `data/validation/gold_configurations.csv` in place, run:

```sh
python -m src.extraction.specification_extractor --manifest data/manufacturer_pilot_manifest.csv
python -m pytest tests/test_extraction_pilot.py
```

PyMuPDF captures page text and pdfplumber captures tables with one-based page, table and row locators. The pilot maps four reviewed layouts to configuration candidates, retaining raw text, normalized values and qualifiers for populated observations. PDF pages without a reviewed template still appear in the raw evidence. The extractor leaves unmapped attributes null and withholds contradictory settings. Independent CCT options are kept separate from documented watt–lumen pairs.

The local `data/validation/extraction_pilot/` folder contains page evidence, candidates, extraction issues, the comparison report, visual inspection notes, and the separate manual correction log. The comparison distinguishes missing predictions from incorrect values and unknown reference fields. The reference set is pending independent owner review. The benchmark measures these pilot layouts and will need new documents to establish performance on unseen layouts.

## Build and query the catalog

```sh
python -m src.catalog.build
python -m pytest tests/test_catalog.py
```

The build checks all 8,519 DLC IDs and uses the existing consolidated CSV, import manifest, provenance and confirmed profiling mapping. It also imports the manufacturer manifest and the original extraction pilot. It writes `data/processed/crossspec.duckdb` and `data/processed/catalog_coverage.summary.json`. Configurations are provisional. DLC fields are source-specific listing observations and selectable options, with no combined tuple assumed. A 2 × 4 ft use designation leaves mounting scope uncertain. Products known to fall outside scope are filtered from the candidate views.

Open the database read-only. Example queries for downstream work:

```sql
SELECT source_type, scope, count(*) AS products
FROM candidate_products GROUP BY source_type, scope;

SELECT c.kind, c.validation_status, e.attribute, e.raw, e.normalized,
       e.unit, e.qualifier, e.locator, s.url
FROM candidate_configurations c
JOIN evidence e USING (configuration_id)
JOIN sources s USING (source_id)
WHERE e.attribute IN ('watts', 'lumens');

SELECT l.dlc_id, o.sheet, o.source_row, s.filename
FROM dlc_listings l JOIN listing_origins o USING (dlc_id)
JOIN sources s USING (source_id)
ORDER BY l.dlc_id LIMIT 5;
```

Model comparisons preserve both sources. An exact model plus a reviewed configuration-level reference is required for a confirmed link. Bracketed model options and unresolved settings remain uncertain. Neither kind of link copies fields between products.

The [project plan](docs/PROJECT_PLAN.md) defines the scope. The [progress log](docs/PROGRESS.md) records setup and validation results.
