# CrossSpec — Constraint-aware AI product crossing engine

Implementation plan | v0.4 | 5 December 2026

## 1. Scope and final deliverable

Business problem. Construction material distributors and lighting sales representatives must compare products across manufacturer catalogs and verify whether alternatives satisfy project-specific technical requirements. CrossSpec will support that review using normalized product data and source evidence. It is a portfolio prototype, not a production procurement system.

### Initial scope

- One category: commercial recessed 2 × 4 ft LED troffers. Build a DLC-first, manufacturer-enriched public-demo catalog. Use DLC for broad structured coverage and original manufacturer documents for configuration evidence; distinguish listings, families, orderable models and valid operating configurations.

- Workflow A: enter technical requirements in natural language and receive ranked candidate configurations. Workflow B (primary business use case): select a reference product or configuration and find alternatives from other manufacturers; confirm which requirements are mandatory before searching.

- Return verified matches, explicitly marked unknowns and optionally near misses, with differences and links to the available DLC or manufacturer source evidence. No automatic assertion of full engineering equivalence.

### Final deliverable

A runnable Python application with a simple search interface, a reproducible catalog ingestion pipeline, a versioned evaluation dataset and a benchmark report. The minimum final version implements both workflows, hybrid retrieval (BM25 + dense embeddings), deterministic configuration-level verification and evidence-backed ranking.

The repository must include installation and run instructions, source manifest, schema, tests, example queries, model/configuration versions, benchmark outputs and limitations. A shareable deployment is preferred; a reproducible local demo is acceptable if hosting is impractical.

### Explicit exclusions and decisions

- No live inventory, pricing, quoting, CAD/BIM integration or professional substitution approval. Publicly listed specifications do not establish availability or suitability for every installation.

- LangGraph is planned after the baseline works; LoRA is an experimental extension contingent on sufficient training data and a defensible baseline. Neither is required for the minimum working demo.

- No performance improvement is assumed. Any resume or demo claims must reflect completed work and measured results.

## 2. Phase 1 — Data foundation and enrichment

Goal: ship a small end-to-end prototype quickly. Reuse the consolidated 8,519 distinct DLC product IDs as the primary catalog input, plus the existing six manufacturer PDFs from four manufacturers. These are source counts, not verified configuration counts. Build the unified pilot first; manufacturer enrichment can continue alongside matching and retrieval. Target 30–50 total distinct specification PDFs, 25–40 distinct families and 8–12 manufacturers as feasible; these are planning targets, not MVP gates. Report actual coverage and do not inflate counts with options or revisions.

### 1.1 Workspace

Reuse the existing Python environment, Git repository, acquisition scripts, PyMuPDF, pdfplumber, pandas, Pydantic and DuckDB. Keep source and generated files under data/; keep code, tests and reproducible build instructions in Git.

### 1.2 Data sources and acquisition

The owner confirms public use of DLC data and H.E. Williams manufacturer data, and has handled manufacturer permissions. Use these sources in the public prototype. No repeat permission research, routine reconfirmation or permission registry maintenance. Keep credentials, raw bulk exports, PDFs and generated artifacts out of Git by default; release only owner-cleared artifacts. Respect rate limits and access controls. Do not initiate paid/external API processing without owner approval.

**A. DLC (primary structured corpus).** Reuse `data/processed/dlc/dlc_products.csv`, import manifest, provenance, profiling mapping and report from Tasks 1.2–1.3. Preserve IDs and raw values; map only confirmed fields. Distinguish reported/tested measurements, nominal size proxies and selectable options. Do not infer recessed mounting from the 2×4 category alone or expand independent option lists into configurations. No new DLC downloads or API work.

[DLC Qualified Products List](https://designlights.org/qpl/)

**B. Manufacturer evidence (secondary corpus).** Reuse the existing six PDFs and pilot extraction. Prioritize H.E. Williams as the first expansion source and use the DLC manufacturer/model distribution to select additional families with likely enrichment overlap. Manufacturer-only products remain eligible for retrieval.

- [H.E. Williams troffer directory](https://hew.com/products/indoor/troffers): select LED and nominal 2×4; include recessed grid and flange; leave performance filters unrestricted. Discover original specification links from product pages, not brochures alone. Start with the uploaded 50 LED Static Troffer (revision 2026-01-19) and test comparable layouts. The owner may supply the PDF locally if not retrievable from the official site.
- [Cooper Metalux catalog](https://www.cooperlighting.com/content/dam/cooper-lighting/resources/programs/marketpro/pdfs/marketpro-panels-troffers-catalog.pdf), [TCP troffer directory](https://www.tcpi.com/product-category/led-luminaires/volumetric-troffers/), [TCP spec library](https://www.tcpi.com/tcp-distributor-hub/spec-sheets/).
- Additional leads: [LSI troffers](https://lsicorp.com/lighting/products/indoor/commercial-lighting/troffers/), [Day-Brite performance troffers](https://www.genlyte.com/en-us/products/product-highlights/day-brite-cfi/performance-troffers), [MaxLite](https://www.maxlite.com/industrial-and-commercial-lighting). Verify current availability and scope; skip inaccessible sources rather than bypassing restrictions.

Combine directory enumeration with exact model searches from DLC. Exclude panels, retrofit kits and non-recessed fixtures; retain multi-size sheets but extract only relevant 2×4 rows. Reuse `data/manufacturer_sources.csv` and the existing downloader. Preserve source/product URLs, manufacturer, family/model anchor, revision, retrieval date, filename, SHA-256 and inclusion/failure status in the manifest. Deduplicate identical bytes and count distinct families separately. No universal crawler.

### 1.3 Extraction and enrichment

Keep the existing four model-specific parsers as pilot baselines, not a scalable solution. Extract text/tables with page locators. For new layouts use reusable rules or schema-constrained LLM extraction where useful; use a local/manual review fallback if an LLM is unavailable. Require raw supporting evidence, units, qualifiers and validation of linked settings. No per-model parser requirement. Validate a small unseen-document sample before processing larger batches; report extraction coverage and errors separately. Never present the in-sample pilot score as generalization accuracy.

**Williams reference case:** 50 LED Static Troffer, pages 1–4. Page 1 gives ordering options and restrictions; page 2 lists base 2×4 lumen packages L33/L59/L90/L130 with (24.9 W, 3469 lm), (48 W, 6231 lm), (67.1 W, 9106 lm), (101.2 W, 13116 lm), at 80 CRI/3500 K/AF12125 shielding, average 120–277 V wattage, ±5% performance variation. CCT/CRI and lens multipliers adjust lumen output, not independently establish adjusted wattage. Store the base observations and formula evidence; calculated lumen estimates are derived, not directly tested. Page 4 driver restrictions and page 1 footnotes constrain ordering compatibility. Do not generate every combination or assert all driver/voltage choices are compatible. Full multiplier evaluation is optional for MVP.

## 3. Phase 1 — Unified catalog and validation

### 1.4 Schema and identity

| Entity | Required content |
| --- | --- |
| sources/documents | Source type (DLC or manufacturer), stable source ID, URL if available, retrieval/export date, revision, filename, checksum and row/page locators. |
| products | Stable product ID, manufacturer, brand, model, family, category, description, DLC source IDs and confirmed identity links. |
| configurations | Stable configuration ID, product ID, nominal size, mounting, watts, delivered lumens, CCT, CRI, voltage, dimming, order code where known, scope/status (documented setting, reported observation or partial pair). |
| evidence | Product/configuration ID, attribute, raw and normalized value, unit, qualifier, source ID, row or page/table locator, directly reported/tested/derived/option evidence type, validation status. |
| options and constraints | Product-level documented options, dependencies, formulas and applicability conditions. May be simple structured fields initially; not independent configuration rows. |

Essential search fields: manufacturer, model/ordering identity, family, fixture category, nominal size, mounting, delivered lumens, input watts, CCT, CRI, voltage and dimming. Useful secondary fields: efficacy, actual dimensions, dimming range, certifications, warranty and lifetime; extract only where documented. Housing, lens, emergency accessories and photometry are optional unless needed for a query.

Normalize units without losing original values, ranges, bounds, nominal versus actual values or uncertainty. Unknown remains unknown. Match across sources only with confirmed manufacturer/brand alias and exact model/configuration evidence; preserve unmatched records and conflicting observations. Never use fuzzy name similarity as proof of equivalence, merge different configurations or fill a DLC row from an unrelated family-level option.

### 1.5 Build and validate

Use Pydantic models and DuckDB. Import all DLC listings into a source layer; publish in-scope or uncertain-scope candidates with explicit scope flags. Exclude known out-of-scope items from search. Preserve manufacturer-only products. Store reported performance tuples only when their common configuration basis is supported. Keep pilot manufacturer evidence pending owner review provisional rather than verified; review the 14 reference rows and correct mismatches before promoting them. Record input and output counts, unlinked and conflicting records, missingness and evidence levels; validate primary/foreign keys, units, bounds and non-invented combinations. Store source-specific observations instead of overwriting conflicts.

### Prototype-first exit criteria

- Reproducible unified catalog, actual coverage counts and passing integrity tests. Account for all 8,519 source IDs, not necessarily 8,519 searchable or verified configurations.
- Preserve existing six-PDF pilot and its 14 reference rows (including partial pairs), with review status and evidence; no unsupported claims of complete verification.
- Documented evidence is sufficient for verified matching only when every mandatory requirement applies to the same configuration. Unknown or conflicting mandatory fields yield unverified status; known violations yield non-match. A product-level option alone does not establish a configuration.
- Begin Phase 2 after Task 1.6; Tasks 1.7–1.8 enrich the catalog independently and are not prerequisites for matching/retrieval/interface. Report enrichment targets, actual achieved coverage and limitations separately.

## 4. Later phases — Implementation roadmap

Proceed through Phases 2–5 after the unified pilot catalog is ready; Tasks 1.7–1.8 can proceed in parallel. Phases 6–7 are planned extensions and may change based on evidence. Add unit tests and update the README at every stage.

| **Phase** | **Work and design** | **Completion criterion** |
| ------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 2\. Matching baseline | Define hard constraints versus preferences. Use SQL/Python to check each valid configuration. Unknown mandatory fields cannot pass; allow a separate unverified status. | Unit tests cover numeric boundaries, missing fields, contradictory settings and no-match cases. |
| 3\. Hybrid retrieval | Index source-backed product and configuration text using BM25 and a pretrained embedding model (e.g., Sentence Transformers + FAISS). Use reciprocal rank fusion; preserve exact model identifiers. Compare to structured filtering. | Return reproducible candidate lists for each retrieval method, then verify all mandatory constraints on compatible evidence; keep unknowns separate. |
| 4\. Product crossing and interface | Implement natural-language requirement extraction with explicit confirmation of ambiguity. Add reference model/configuration selection and cross-manufacturer comparison. Rank eligible candidates by stated preferences; show evidence and near misses separately. | Both workflows work end-to-end on real pilot data. The interface distinguishes verified, failed and unknown requirements. |
| 5\. MVP evaluation and release | Freeze a test query set; compare baseline methods and manual research workflow. Package runnable app, tests, source manifest, README and demo examples. | Benchmark report and reproducible demo are complete. Limitations and failure cases are visible. |
| 6\. Agentic orchestration (planned) | Use LangGraph for stateful requirement extraction, retrieval, evidence checking and bounded retries. Stop or ask for clarification when evidence is insufficient. | Test successful, ambiguous and no-match paths; compare reliability, cost and latency to the non-agentic version. |
| 7\. Reranking / LoRA (tentative) | Introduce pretrained cross-encoder; evaluate incremental value. If sufficient independent labels exist, train LoRA adapters on domain relevance pairs including hard negatives. | Compare original and adapted rerankers on identical held-out candidates. Report gains, regressions or no improvement; skip training if data is inadequate. |
| 8\. Final packaging | Integrate only justified improvements. Deploy if practical; publish reproducible instructions, examples and benchmark results. | All final deliverable criteria met; optional features clearly marked completed or deferred. |

### Key design constraints

Use deterministic checks for numerical and categorical requirements; model relevance scores cannot override failed mandatory constraints. Do not silently relax requirements during retries. Product-to-product crossing must use confirmed project requirements rather than treating every reference-product attribute as mandatory.

## 5. Evaluation and definition of done

### Evaluation design

Create queries with explicit requirements and reference products from the catalog; label eligible configurations independently using evidence, and distinguish incomplete evidence from confirmed non-matches. Start with approximately 30 diverse queries, including no-match, missing-data, boundary and cross-configuration traps. Label eligible configurations independently of retrieval outputs; distinguish hard eligibility from graded preference. Treat constructed queries as synthetic tasks, not actual customer requests.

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
