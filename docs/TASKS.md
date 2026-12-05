# CrossSpec — Implementation tasks

Status (2026-12-05): prototype-first DLC + manufacturer architecture. Tasks 1.1–1.4 accepted based on repository review and reported local validation; 1.5 implementation complete, reference review pending. No later implementation started.

## Workflow

Read AGENTS.md and relevant PROJECT_PLAN.md sections. Execute only explicitly assigned tasks. Synchronize before work, preserve user changes, run tests, update README/PROGRESS as appropriate, commit and push permitted code. Owner maintains this queue and instructional documents; Codex reports implementation status and blockers, not official acceptance. Preserve original specifications in Git history.

The owner confirms public use of DLC data and H.E. Williams manufacturer data, and has handled manufacturer permissions. Use these sources in the public prototype. No repeat permission research, routine reconfirmation or permission registry maintenance. Keep credentials, raw bulk exports, PDFs and generated artifacts out of Git by default; release only owner-cleared artifacts. Respect rate limits and access controls. Do not initiate paid/external API processing without owner approval.

## Task queue

| ID | Task | Status | Dependency |
| --- | --- | --- | --- |
| 1.1–1.4 | Setup, DLC consolidation/profile, PDF pilot collection | Completed | — |
| 1.5 | PDF extraction pilot | Implemented; owner review pending | 1.4 |
| 1.6 | Unified DLC + manufacturer catalog | Ready for assignment | 1.2–1.3; provisional 1.5 evidence allowed |
| 1.7 | DLC-guided manufacturer PDF expansion | Ready for assignment | 1.4 |
| 1.8 | Structured extraction and enrichment | Specified; awaiting new PDFs | 1.6, 1.7 pilot batch |
| 2.1 | Deterministic constraint matching | Specified | 1.6 |
| 3.1–3.3 | BM25, dense, hybrid retrieval | Specified | 2.1 baseline |
| 4.1–4.3 | Requirement extraction, crossing, UI | Specified | 2.1, 3.3 |
| 5 | MVP evaluation and packaging | Planned | 4.3 |

Tasks 1.6 and 1.7 may be assigned together with separate progress entries. After 1.6, Phase 2 need not wait for enrichment. Do not auto-start additional tasks. Phase 6–8 remain conditional in PROJECT_PLAN.md.

## Active / ready work

### Task 1.5 — Extraction pilot closeout

Preserve the original six-PDF extraction and 14 reference rows. Owner reviews source pages and gold values, especially partial pairs, repeated labels and conflicting lumens. Correct only evidence-supported errors; retain review status and separate correction log. Report 154/155 reference fields covered and 154/154 compared correct as **reported in-sample pilot results**, not unseen-data performance. Unreviewed manufacturer observations may enter 1.6 as provisional; never label them independently verified. No generalized extraction work required for closeout.

### Task 1.6 — Unified DLC + manufacturer catalog

**Objective:** Build the queryable catalog now using existing inputs; do not wait for additional PDFs.

1. Read the existing DLC import/profiling outputs and confirmed column mapping; reconcile all 8,519 unique source IDs, preserving raw IDs, source rows and original records. Separate known out-of-scope records from uncertain scope; do not infer mounting from nominal primary-use category.
2. Implement Pydantic models and DuckDB tables per plan §1.4: sources/documents, products, configurations, evidence and product-level options/constraints. Store partial watt–lumen pairs and reported observations distinctly from complete documented settings; preserve units, bounds, qualifier and provenance. Unknown values stay null.
3. Import existing manufacturer manifest and extraction candidates, preserving review status and conflicts. Confirmed manufacturer/brand alias + exact model/configuration evidence required for links. Record uncertain matches without merging; retain both DLC-only and manufacturer-only records. Do not borrow attributes across settings.
4. Build deterministic import/normalization, integrity checks and repeatable output; preserve raw data. Report source IDs, products, configurations, scope exclusions, uncertain matches, conflicts and per-field coverage by source. Separate provisional from verified evidence.
5. Provide a documented CLI and minimal sample queries for Phase 2; no search or PDF expansion in this task.

**Deliverables:** `src/catalog/` schema, normalization, linking, validation and build modules (or equivalent), `tests/test_catalog.py`, `data/processed/crossspec.duckdb`, local catalog/coverage report.

**Acceptance:** All source IDs reconciled; stable keys and relationships; repeatable load; synthetic tests for unknowns, aliases, conflicting sources, distinct options and partial tuples; no unsupported verified combinations; source evidence retrievable; known out-of-scope records excluded from candidate search. No manufacturer expansion gate.

### Task 1.7 — DLC-guided manufacturer PDF discovery and collection

**Objective:** Expand the six-PDF corpus toward 30–50 total distinct specification PDFs (25–40 families, 8–12 manufacturers if feasible); targets are not hard MVP gates.

1. Profile DLC manufacturer/model coverage using the existing mapping. Prioritize promising overlap and diverse families; combine directory enumeration and exact model searches. Start with [H.E. Williams troffers](https://hew.com/products/indoor/troffers): LED, 2×4, recessed grid/flange; leave performance filters open. Include 50 LED Static Troffer; verify official PDF URL/revision, or register owner-supplied PDF with source provenance. The uploaded PDF is not assumed present in the local repo.
2. Discover Williams series and other manufacturers using plan §1.2(B). Verify each candidate offers relevant 2×4 recessed models. Exclude panels and retrofit kits; keep multi-size documents with explicit 2×4 rows. Prefer actual specification/ordering documents over brochures.
3. Populate existing `data/manufacturer_sources.csv` with supported model/family anchors and exact PDF/source URLs. Reuse `manufacturer_acquisition.py` and manifest, with only necessary compatibility changes (e.g., legitimate family-level ordering documents). Preserve checksums, revisions, provenance and failures; skip inaccessible sites rather than bypassing controls.
4. Collect in small batches (first 5–10 additional PDFs, prioritize Williams). Report totals across old/new PDFs, distinct families/models/manufacturers, confirmed or possible DLC overlap and outstanding leads. Avoid redundant downloads and stop at the target or documented shortfall.

**Deliverables:** Updated local source list, manufacturer manifest, PDFs, collection report and any necessary tested discovery/downloader changes.

**Acceptance:** Every accepted PDF readable, in scope and traceable; duplicate bytes/revisions not inflated as distinct families; no assumed overlap; actual counts and failed sources reported. No extraction or permission bookkeeping.

### Task 1.8 — Structured PDF extraction and catalog enrichment

**Objective:** Enrich the unified catalog from additional PDFs without a custom parser per product.

1. Reuse page-text/table parser and existing pilot rules. Define structured extraction contract with product/configuration identity, raw and normalized fields, units, qualifiers, one-based page/table locator and evidence type. Cover essential fields in plan §1.4; optional fields only when readily supported.
2. Use reusable rules or LLM-assisted structured JSON for heterogeneous layouts; no paid/external API without approval. If unavailable, use local/manual evidence extraction for a bounded batch. Validate schema and source spans/rows deterministically; unsupported values remain unknown.
3. Include Williams 50 LED as a regression case: preserve four documented 2×4 base watt–lumen tuples, base CCT/CRI/lens and ±5% qualifier; retain CCT/CRI and lens factors separately. Derived lumen estimates must be labeled, never assume adjusted wattage; do not fabricate option combinations or ignore driver/voltage restrictions. Full formula evaluator optional.
4. Independently transcribe a small unseen-document sample (e.g., 3–5 PDFs, 10–20 evidence-backed rows) before tuning; report field-level correct/compared, missing, incorrect and unsupported predictions. Review discrepancies. Separate development and held-out results.
5. Integrate validated records using the 1.6 schema and linking rules. Keep incomplete/unreviewed data provisional; do not overwrite conflicts. Process additional batches only after checks pass; report actual enriched coverage, not just acquired PDF counts.

**Deliverables:** Reusable extraction module(s), evidence contract, tests, local extracted observations, evaluation/issue report, updated catalog.

**Acceptance:** Evidence for populated matching attributes; no unsupported tuples; regression tests for Williams base conditions and unknown adjusted wattage, contradictory data and multi-size filtering; reproducible enrichment with reported actual coverage and limitations. No requirement to exhaust all PDFs for MVP.

## Next implementation tasks

### Task 2.1 — Deterministic matching

Define typed mandatory/preference constraints, comparison operators, units and evidence-aware compatibility. Evaluate a single supported configuration at a time; known violation = fail, unresolved mandatory evidence = unverified, all mandatory supported = verified. Handle bounds, approximate values, selectable options and scope flags conservatively; do not combine configurations. Provide Python/SQL baseline and structured per-attribute reasons. Tests cover boundary, unknown/conflict, partial pair, cross-setting trap, derived versus observed, and no-match. Deliver `src/matching/` and tests.

### Tasks 3.1–3.3 — Hybrid retrieval

- **3.1 BM25:** Build searchable source-backed text with exact model/brand tokens and stable product/configuration IDs. Return top-K with scores; test exact model search, reproducibility and empty/no-match behavior.
- **3.2 Dense:** Use a pinned pretrained embedding model and local vector index; retain ID mapping and model/index version. Test retrieval determinism and ID integrity; no fine-tuning.
- **3.3 Hybrid:** Combine rankings with reciprocal rank fusion; compare against structured filtering and both retrieval baselines. Run deterministic verification after retrieval, separate verified/unverified/non-match; rank eligible candidates by preferences. Report candidate coverage and avoid treating retrieval score as evidence. Deliver `src/retrieval/`, tests and reproducible index build.

### Tasks 4.1–4.3 — End-to-end prototype

- **4.1 Natural-language requirements:** Translate query into typed constraints, distinguish mandatory/preference, surface ambiguity for confirmation and reject unsupported fields. Use schema-validated parser/LLM with deterministic checks; no paid API without approval. Test examples, ambiguity and malformed outputs.
- **4.2 Product crossing:** Select reference by exact model/configuration, confirm relevant requirements, retrieve cross-manufacturer alternatives and expose evidence-backed differences. Do not assume all reference attributes are mandatory. Test uncertain reference and no-match cases.
- **4.3 Interface:** Simple runnable search/crossing UI with query confirmation, filters, ranked results, evidence links and explicit verified/unverified status. End-to-end tests/examples for both workflows. Document setup and limitations; do not deploy without approval.

Phase 5: freeze evaluation queries, independently label eligible configurations, benchmark retrieval and constraint compliance, package runnable demo. Detailed evaluation follows PROJECT_PLAN.md. Optional LangGraph and LoRA only after baseline evidence.

## Completed / archived

- **1.1:** Repository/environment setup accepted 2026-11-28.
- **1.2:** Five XLSX batches consolidated, duplicate headers fixed, 8,519 distinct IDs reconciled, local checks reported passed 2026-11-28.
- **1.3:** DLC profile and mapping complete 2026-11-28; missing mounting, dimensions and configuration evidence inform revised design.
- **1.4:** Six PDFs across four manufacturers acquired and checked 2026-11-28.
- **1.5:** Pilot implemented 2026-12-05; acceptance pending independent gold review, see closeout above.

See [PROGRESS.md](PROGRESS.md) for implementation evidence and [prior full specifications](https://github.com/JoyChang10/CrossSpec/blob/eb58755bc4e4912885198a67c08e7d75256f8d4a/docs/TASKS.md). Historical source separation instructions are superseded by owner-confirmed DLC public use and this revised plan.
