# Prototype build plan (for Claude Code)

The prototype runs the architecture on the 5,000-file sample, locally on the Mac. Files are read from S3 through the presigned URLs (no bulk download); parsed JSON and a raw copy of OCR-needed files live under `$DATA_ROOT`. Each box maps to a local stand-in with the same interface, so it ports to AWS without redesign.

| Production | Prototype stand-in |
| --- | --- |
| Step Functions Distributed Map | `pipeline/run.py`: child runs of 200 files on a process pool; same input (list of keys) and output |
| SQS + Lambda batcher | `ingest_queue` table in Postgres + a polling batcher |
| S3 (raw files) | Read in place over the presigned URLs (`conqr/source.py`); raw copy kept only for files that need OCR |
| S3 (normalised JSON) | `$DATA_ROOT/parsed/` |
| RDS Postgres | Postgres 16 in Docker |
| OpenSearch | OpenSearch 2.19 in Docker (hybrid search with RRF) |
| API Gateway + SSO | FastAPI with an `X-Org-Id` header standing in for SSO |
| Qwen3 on vLLM | Gemini API: Gemini embedding model for the shortlist and chunks, Gemini Flash for rerank/classify |
| Mistral OCR 4.1 batch | The real API (needs `MISTRAL_API_KEY`) |
| OCRia-1 | LlamaParse API, or log weak blocks only (check the OCRia-1 licence first) |
| Extractor | Gemini Flash in batch mode (`GEMINI_API_KEY`); Gemini 3.1 Pro for retries |
| Schema agent, answer writer, query planner | Gemini 3.1 Pro (planner: Gemini Flash) |

Run `python eval/run_eval.py` at the end of every phase. The targets below are bars to aim for. Report the real number either way, and never tune on the test split.

## Phase 0: Setup
- `uv` project, Python 3.11, `docker-compose.yml` (Postgres, OpenSearch), `.env.example` (`DATA_ROOT`, `DATABASE_URL`, `OPENSEARCH_URL`, `GEMINI_API_KEY`, `MISTRAL_API_KEY`).
- Postgres tables:
  - `files` (key, org_id, family, kind, is_primary, sha256, status, version, active_version)
  - `run_state`
  - `ingest_queue`
  - `schemas` (versioned)
  - `metadata_values` (doc_id, field, value, quote, page, status, schema_version, extraction_version)
  - `audit_log`
  - `cost_log`
- **Done when:** `docker compose up` works and `python eval/test_harness.py` passes.

## Phase 1: Sample (no download: files are read from S3 during parsing)
- `python scripts/select_sample.py` (already run: `data/sample_5000.csv`, about 7.7 GB).
- `python scripts/download_sample.py` to `$DATA_ROOT/raw/`. The links expire on 16 Dec 18:49 UTC.
- `python eval/build_cases.py stage1` (already run: `eval/cases/`).
- **Done when:** 99%+ of files are `ok`, every size matches, and `data/download_manifest.csv` holds SHA-256 for each.

## Phase 2: Stage 1, steps 1–3 (intake, family + primary, repair)
- Idempotency key, real type from bytes, safe unzip, family grouping, and primary choice (the rule is already in `select_sample.py`).
- PDF repair with pikepdf; split huge PDFs and Federal Register issues.
- Manifests and case pages go to Postgres.
- **Done when:** the primary is picked right for 100% of families in `parse_cases.jsonl`, and zip and huge files are handled.

## Phase 3: Stage 1, steps 4–7 (lanes, normalise, checks), without paid OCR
- Lanes: PDF (text-layer test per page, PyMuPDF), HTML → markdown, XML (lxml, CLML), JSON (field map).
- Scanned or garbled pages go to `out/ocr_queue.csv` and aren't OCR'd yet.
- Normalise to the canonical JSON in `eval/README.md`. Run parse checks. Write `out/parse_results.csv`. Parse twin files in check mode.
- Temporary errors are retried with backoff; permanent ones go straight to the failed list.
- **Targets:** 97%+ of primaries pass, 100% right lane, median twin CER under 5%.

## Phase 4: OCR
- Mistral OCR 4.1 batch on `ocr_queue.csv`, with block confidence. Weak pages and table blocks go to OCRia-1 (or get logged).
- Log cost to `cost_log`.
- **Done when:** every queued page has text or sits in the review queue, and the cost per page is reported.

## Phase 5: Classification
- Path label for the pipeline itself.
- For `classify.jsonl`, run the Qwen3 cascade with the path **hidden**, on the test split.
- **Target:** macro F1 0.85+. Report the weakest kinds.

## Phase 6: Schema agent
- Plain Python tool loop with the tools in `docs/ARCHITECTURE.md`. One run per family schema; layered schemas; field dictionary.
- Publish rules: brand-new types need a person (you approve them in a CLI prompt); revisions that pass are published automatically.
- **Done when:** every kind in the sample has an approved schema version, and each run's log (prompt, tool calls, cost) is saved.

## Phase 7: Extraction and validation
- Publisher fields first, only the pages that hold the fields, and every value with its quote and page.
- Haiku batch as the baseline; validation as in ARCHITECTURE.md; failures go to a stronger model, then the review queue. Write `out/metadata.jsonl`.
- Hand-label `eval/cases/extract_gold_todo.csv` into `extract_gold.csv`, about 4 hours.
- **Targets:** silver F1 0.85+, gold F1 reported, 95%+ of quotes found.

## Phase 8: Index
- Parent–child chunks: children about 250 tokens with a context header, parents up to about 2,000.
- Embed with Qwen3-Embedding-0.6B. OpenSearch index `docs-v1` behind the alias `docs-live`. Every chunk carries `org_id`, `doc_id` and `version`.
- **Done when:** all parsed primaries are indexed, and an org-filtered hybrid query returns results.

## Phase 9: Router and answering
- FastAPI `/ask`: org header, answer cache, query planner (Haiku, JSON out), entity lookup in the org, routes 1–4, answer writer (Sonnet), citation check, audit log.
- Then:
  - `python eval/build_cases.py rag`
  - write `rag_route2.jsonl` from the todo file
  - run every case into `out/rag_answers.jsonl`
- **Targets:**
  - **org leaks 0** (hard rule)
  - right route 90%+
  - not-found right 90%+
  - Recall@10 0.8+ on search

## Phase 10: Updates and versioning
- Run `eval/cases/version_cases.jsonl`:
  - modify: append the marker → v2 → pointer flip
  - delete: hidden at once
  - move org
- Write `out/version_results.jsonl`.
- **Done when:** all cases pass. Before the flip, the marker question returns "not found"; after it, it returns the code.

## Phase 11: Report
- Final `eval/reports/latest.md`. Put the real numbers into the architecture doc's "How we know it works" table.

## Order if time is short
Phases 0–3 and 5 need no paid API and prove the pipeline at scale. Then 8–9 on the files that are already parsed, then 6–7, then 4 and 10.
