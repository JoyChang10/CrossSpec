# CrossSpec — Constraint-aware AI product crossing engine

Implementation plan | v0.3 | 28 November 2026

## 1. Scope and final deliverable

Business problem. Construction material distributors and lighting sales representatives must compare products across manufacturer catalogs and verify whether alternatives satisfy project-specific technical requirements. CrossSpec will support that review using normalized product data and source evidence. It is a portfolio prototype, not a production procurement system.

### Initial scope

- One category: commercial recessed 2 × 4 ft LED troffers. Build the public-demo catalog independently from permitted manufacturer sources; distinguish product models from valid operating configurations.

- Workflow A: enter technical requirements in natural language and receive ranked candidate configurations. Workflow B (primary business use case): select a reference product or configuration and find alternatives from other manufacturers; confirm which requirements are mandatory before searching.

- Return verified matches, explicitly marked unknowns and optionally near misses, with differences and links to original datasheets. No automatic assertion of full engineering equivalence.

### Final deliverable

A runnable Python application with a simple search interface, a reproducible catalog ingestion pipeline, a versioned evaluation dataset and a benchmark report. The minimum final version implements both workflows, hybrid retrieval (BM25 + dense embeddings), deterministic configuration-level verification and evidence-backed ranking.

The repository must include installation and run instructions, source manifest, schema, tests, example queries, model/configuration versions, benchmark outputs and limitations. A shareable deployment is preferred; a reproducible local demo is acceptable if hosting is impractical.

### Explicit exclusions and decisions

- No live inventory, pricing, quoting, CAD/BIM integration or professional substitution approval. Publicly listed specifications do not establish availability or suitability for every installation.

- LangGraph is planned after the baseline works; LoRA is an experimental extension contingent on sufficient training data and a defensible baseline. Neither is required for the minimum working demo.

- No performance improvement is assumed. Any resume or demo claims must reflect completed work and measured results.

## 2. Phase 1 — Data collection and exploration

Goal: build a traceable catalog in two passes: a 6–10 datasheet exploration pilot (at least 3 manufacturers; 10–20 verified configurations), then a larger search corpus. Proposed expansion target: 100–200 distinct product families, subject to access and actual category coverage. Count families, models and configurations separately; do not inflate diversity with selectable settings.

### 1.1 Set up the workspace

Create a Git repository, a Python virtual environment and a requirements file. Start with PyMuPDF, pdfplumber, pandas, Pydantic and DuckDB. Add a README recording scope, assumptions and decisions. Use local storage for original PDFs; publish files only if redistribution is permitted.

Initial paths: data/raw/ (PDFs), data/source_manifest.csv, data/processed/ (catalog tables), data/validation/ (gold records and issue log), notebooks/01_explore.ipynb, src/ingestion/, src/extraction/, tests/. Keep API keys outside version control.

### 1.2 Acquire data: access, coverage and provenance

The owner confirms manufacturer permissions have been obtained and manages data-use authorization. Do not repeat permission or terms-of-use research, request routine reconfirmation, or create/update a separate permissions registry. Use DLC only within the owner-approved local scope; keep DLC data and derivatives separate from the demo and out of Git and external services. The owner handles any new or expanded data-use authorization. Retain technical source provenance and respect access controls and rate limits.

A. Manufacturer pilot. The six links below are individual product/family examples for schema design, not the final dataset. Confirm availability, exact model, revision and product scope before collection.

[Cooper Lighting — Metalux Achieva](https://www.cooperlighting.com/global/brands/metalux/10430342/achieva_-recessed-selectable/24ars-l3c3-unv)

[Lithonia Lighting — ESL Series](https://lithonia.acuitybrands.com/products/detail/655326/lithonia-lighting/2esl4-troffer/esl-series-led-2x4-louvered-luminaires)

[Lithonia Lighting — GTL Series](https://lithonia.acuitybrands.com/products/detail/207809/lithonia-lighting/gtl-series/gt-series-general-purpose-recessed-led-troffer)

[RAB Lighting — T34](https://www.rablighting.com/feature/led-troffer-t34?product=T34-2X4-30N%2FD10)

[MaxLite — ArcMax G2](https://www.maxlite.com/products/arcmax-troffer-selectable-controls-ready-g2/)

[EarthTronics — example datasheet (PDF)](https://www.earthtronics.com/wp-content/uploads/11605-LTF2X4WSCCTD1-Spec-Sheet-10.17.pdf)

B. DLC feasibility check (optional; not a dependency).

1\. Reuse the existing five manually exported SSL QPL batches and the local consolidated dataset. No additional permission review or API work is required.

[DLC Qualified Products List (QPL)](https://designlights.org/qpl/)

[DLC API and Data Access User Guide](https://designlights.org/wp-content/uploads/2024/02/DLC_API-and-Data-Access-User-Guide_FINAL_Jan2024.pdf)

2\. Profile the local dataset within its owner-approved use. Record export filters/date, observed 2,500-record export limit, fields, row counts, distinct manufacturers/models/families and missingness.

3\. Do not scrape DLC or automate browser downloads. API mode is deferred; no paid subscription is required. DLC is optional and remains local; continue manufacturer collection independently.

C. Scale the independent manufacturer corpus. Discover product families from category catalogs and specification libraries; use model identifiers to locate original PDFs. Initial discovery sources (availability to verify):

[Cooper Metalux panels and troffers catalog](https://www.cooperlighting.com/content/dam/cooper-lighting/resources/programs/marketpro/pdfs/marketpro-panels-troffers-catalog.pdf)

[TCP volumetric troffers category](https://www.tcpi.com/product-category/led-luminaires/volumetric-troffers/)

[TCP specification sheet library](https://www.tcpi.com/tcp-distributor-hub/spec-sheets/)

[Border States troffer category (discovery only)](https://www.borderstates.com/All-Products/Lighting/Lighting-Fixtures-Components/Indoor-Lighting/Troffers/c/ECom_Cat_108011)

Build a URL manifest, deduplicate by manufacturer + model and document checksum, and download PDFs from manufacturer sources using Python requests. Respect rate limits, log errors and use manual downloads when automated access is unavailable. Do not bypass access controls. Local downloading, parsing, BM25 and embedding inference do not require paid LLM API calls.

For every accepted PDF, record document ID, manufacturer, family, exact URL, retrieval date, revision, local filename, checksum and inclusion status. Keep superseded revisions separate. Record inaccessible or ambiguous sources. Keep restricted datasets, derived records, embeddings and model weights out of public releases unless explicitly permitted.

### 1.3 Inspect documents before automating

Read at least one PDF from each manufacturer. Identify ordering codes, fixed versus selectable attributes, performance tables, footnotes, units, nominal versus actual values, and conditional options. Use PyMuPDF for page-level text and pdfplumber for tables; compare extracted output with the actual page layout. Record parsing failures and ambiguous cells in an issue log. Use manual extraction for complex tables in the pilot; add OCR or LLM extraction only where needed.

## 3. Phase 1 — Catalog construction and validation

### 1.4 Define the catalog schema

| **Table / unit** | **Required fields and purpose** |
| ---------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| documents / source PDF | document_id, manufacturer, URL, retrieved_at, revision, filename, checksum. Source provenance. |
| products / identifiable model | product_id, manufacturer, model_number, family, category, description. Do not treat a family as an orderable model. |
| configurations / valid setting or orderable option | configuration_id, product_id, nominal dimensions, mounting type, wattage_w, lumens, cct_k, cri, supported voltage(s), dimming protocol, option/ordering code if known. |
| evidence / attribute observation | evidence_id, configuration_id (or product_id), attribute, raw value/text, document_id, page (1-based), table/row or locator, normalized value, validation status. |

Represent unavailable or conflicting values as unknown, not zero or guessed values. Use ranges or explicit sets for supported values where documented. Preserve original units and qualifiers; normalize W, lm, K, V and dimensions. Store nominal and actual dimensions separately where relevant. Do not form Cartesian products of selectable settings unless the document supports those combinations.

### 1.5 Build and validate the first extraction pipeline

**A. Create gold records.** Manually transcribe 10–20 valid configurations with page-level evidence. Include at least one selectable family and one fixed configuration, if available.

**B. Implement parsing.** Extract page text and tables; map manufacturer-specific terminology to the schema. If using an LLM, require schema-valid JSON with evidence; reject unsupported values and log failures.

**C. Validate.** Check unique IDs, foreign keys, units, positive numeric values, required metadata and supported configurations. Compare extracted fields against gold records; report correct/compared and missing counts by attribute. Review every mismatch before using pilot data.

D. Persist. Export products, configurations and evidence to DuckDB and CSV/JSONL. Keep a reproducible script and manual correction log. For owner-directed DLC validation within its approved local scope, match private validation records by normalized manufacturer + exact model identifier; compare only like-for-like configurations and log conflicts rather than merging blindly.

### Phase 1 exit criteria

- Pilot: at least 3 manufacturers, 6–10 datasheets and 10–20 verified configurations with source URLs/page references for all populated matching attributes.

- No unresolved contradictions or unsupported attribute combinations in records marked verified; unknown values remain explicitly marked.

- Catalog loads reproducibly; schema checks pass; extraction errors and manual corrections are documented. Save a small gold set and extraction comparison report.

- Expansion: record the actual count of distinct families, models and configurations and the coverage by manufacturer. Aim for 100–200 families; if unavailable, document the shortfall and limit evaluation claims. Expand only after pilot checks pass.

- Data separation: collection methods and technical provenance documented; no DLC data or derivatives in the public corpus. DLC validation is optional, with a manufacturer-only fallback.

If insufficient documents are accessible, substitute a manufacturer or report reduced coverage. If necessary, use a local demo with permitted data or a clearly labeled synthetic public demo. Never fabricate real product records.

## 4. Later phases — Implementation roadmap

Proceed in order through Phase 5 for the MVP. Phases 6–7 are planned extensions and may change based on evidence. Add unit tests and update the README at every stage.

| **Phase** | **Work and design** | **Completion criterion** |
| ------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 2\. Matching baseline | Define hard constraints versus preferences. Use SQL/Python to check each valid configuration. Unknown mandatory fields cannot pass; allow a separate unverified status. | Unit tests cover numeric boundaries, missing fields, contradictory settings and no-match cases. |
| 3\. Hybrid retrieval | Index configuration-level text using BM25 and a pretrained embedding model (e.g., Sentence Transformers + FAISS). Use reciprocal rank fusion; preserve exact model identifiers. Compare to structured filtering. | Return reproducible candidate lists for each retrieval method, then verify all mandatory constraints. |
| 4\. Product crossing and interface | Implement natural-language requirement extraction with explicit confirmation of ambiguity. Add reference model/configuration selection and cross-manufacturer comparison. Rank eligible candidates by stated preferences; show evidence and near misses separately. | Both workflows work end-to-end on real pilot data. The interface distinguishes verified, failed and unknown requirements. |
| 5\. MVP evaluation and release | Freeze a test query set; compare baseline methods and manual research workflow. Package runnable app, tests, source manifest, README and demo examples. | Benchmark report and reproducible demo are complete. Limitations and failure cases are visible. |
| 6\. Agentic orchestration (planned) | Use LangGraph for stateful requirement extraction, retrieval, evidence checking and bounded retries. Stop or ask for clarification when evidence is insufficient. | Test successful, ambiguous and no-match paths; compare reliability, cost and latency to the non-agentic version. |
| 7\. Reranking / LoRA (tentative) | Introduce pretrained cross-encoder; evaluate incremental value. If sufficient independent labels exist, train LoRA adapters on domain relevance pairs including hard negatives. | Compare original and adapted rerankers on identical held-out candidates. Report gains, regressions or no improvement; skip training if data is inadequate. |
| 8\. Final packaging | Integrate only justified improvements. Deploy if practical; publish reproducible instructions, examples and benchmark results. | All final deliverable criteria met; optional features clearly marked completed or deferred. |

### Key design constraints

Use deterministic checks for numerical and categorical requirements; model relevance scores cannot override failed mandatory constraints. Do not silently relax requirements during retries. Product-to-product crossing must use confirmed project requirements rather than treating every reference-product attribute as mandatory.

## 5. Evaluation and definition of done

### Evaluation design

Create queries with explicit requirements and reference products from the verified catalog. Start with approximately 30 diverse queries, including no-match, missing-data, boundary and cross-configuration traps. Label eligible configurations independently of retrieval outputs; distinguish hard eligibility from graded preference. Treat constructed queries as synthetic tasks, not actual customer requests.

| **Question** | **Method / metric** |
| ---------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Does retrieval find eligible products? | Compare structured filtering, BM25, dense search and hybrid retrieval. Report Recall@K and Precision@K against labeled eligible configurations; use a fixed K and state how short result lists are handled. |
| Does ranking improve? | Compare RRF, pretrained cross-encoder and optionally LoRA. Report NDCG@10 using documented graded relevance; keep candidate sets fixed for reranker-only comparisons. |
| Are recommendations compliant? | Count returned verified recommendations violating ≥1 hard requirement, divided by all returned verified recommendations. Also report unknown/abstention rates and recall to avoid rewarding empty results. |
| Is research faster? | Time equivalent manual and AI-assisted tasks against the same source corpus and success criteria, including human verification. Report sample size, time distribution and task success; compare paired task times. |
| What are the trade-offs? | Measure end-to-end latency (median and p95), API usage/cost if applicable, and extraction errors; record hardware, model versions and cache conditions. |

For fine-tuning, separate train, validation and test by reference product family and query grouping where feasible; check near-duplicates and avoid tuning on test labels. A tiny pilot is insufficient to establish generalization. Use results to decide whether additional data or model complexity is warranted.

### Resume targets are not results

The previously discussed 70% research-time reduction, 35% reduction in non-compliant recommendations and 18% NDCG@10 improvement are hypothetical targets only. They are not acceptance requirements or measured outcomes. Report actual values, baseline definitions and relative versus absolute changes. If the evidence is weak, omit the figures.

### Final acceptance checklist

- Two working workflows, a source-linked product catalog and a hybrid search pipeline with configuration-aware verification.

- No unverified candidate labeled as a confirmed match; tests for failure cases pass.

- Documented, reproducible evaluation and honest limitations; optional LangGraph/LoRA status stated explicitly.

- Runnable repository with setup instructions and a demo (hosted or local); all released data, indexes and model artifacts cleared for the intended use.
