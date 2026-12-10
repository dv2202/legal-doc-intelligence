# Eval harness

Scores every stage of the prototype against fixed test cases. Run it after each phase; it scores whatever outputs exist so far.

```
python eval/build_cases.py stage1                       # once, right after the sample is chosen
python eval/build_cases.py rag --parsed $DATA_ROOT/parsed --metadata out/metadata.jsonl   # after Stage 2
python eval/run_eval.py                                 # any time -> eval/reports/latest.md
python eval/test_harness.py                             # self-test of the harness itself
```

## Where the answers come from

| Stage | Gold labels | Cost to make |
| --- | --- | --- |
| Parsing | File type from the index; twin files (legislation XML vs PDF, UKSC HTML vs PDF) give a text to compare against | Free |
| Classification | Document kind from the file path; the system never sees the path | Free |
| Extraction (silver) | Fields the path gives away: dates, CNR numbers, case IDs, docket numbers, form and exhibit numbers, statute year and number | Free |
| Extraction (gold) | `cases/extract_gold_todo.csv`: 240 test files, about 6 per kind, labelled by hand into `cases/extract_gold.csv` | About 4 hours |
| RAG routes 1, 3, 4 | Built from path labels, metadata and rare terms in the parsed text | Free |
| RAG route 2 | `cases/rag_route2_todo.jsonl`: write one question per passage into `cases/rag_route2.jsonl` | About 1 hour |
| Not found, isolation, ambiguity | Made-up IDs; org_b files asked about from org_a; vague questions that match many files | Free |
| Versioning | `cases/version_cases.jsonl`: change, delete and move-org actions | Free |

The split is by group (court + year, SEC filer, statute type + year), so near-copies never sit in both dev and test. Tune prompts and thresholds on dev only. The org assignment (org_a / org_b) in the sample drives the isolation tests.

## What the system must write

All paths are relative to `out/` unless stated. `doc_id` is the primary file's key from the sample.

**`$DATA_ROOT/parsed/<doc_id with / replaced by __>.json`**: the canonical JSON every parser writes.
```json
{"org_id": "org_a", "doc_id": "raw/legislation/eur/2005/1252/revised__data.xml", "version": 1,
 "content_hash": "sha256:…", "pipeline_version": "parse-1.0",
 "pages": [{"n": 1, "method": "text-layer|ocr-mistral|ocr-ocria", "ocr_confidence": null}],
 "blocks": [{"id": "b1", "type": "heading|paragraph|table|list", "text": "…", "page": 1, "start": 0, "end": 120}]}
```
Twin files named in `parse_cases.jsonl` (`twin_key`) are parsed too, in check mode, so the twin comparison can run.

**`parse_results.csv`**: `key, family, status (pass|temporary_error|permanent_error|skipped), lane, is_primary, n_pages, ocr_pages, error`

**`classify.jsonl`**: `{"doc_id", "predicted_kind", "confidence", "method": "path|cascade|llm|unknown"}`. For this file only, the classifier must run with the path hidden.

**`metadata.jsonl`**: one line per document
```json
{"doc_id": "…", "org_id": "org_a", "kind": "…", "schema_version": "judgment-v2",
 "fields": {"order_date": {"value": "2019-11-14", "quote": "…", "page": 1, "status": "ok|absent|pending|review"}}}
```

**`rag_answers.jsonl`**: one line per question in `rag_cases.jsonl` (and `rag_route2.jsonl`)
```json
{"case_id": "…", "route": "metadata_fact|one_file|search|list_all|ask_user",
 "answer": "…", "citations": [{"doc_id": "…", "page": 3, "quote": "…"}],
 "retrieved": ["doc_id ranked"], "not_found": false, "asked_user": false,
 "latency_ms": 1200, "cost_usd": 0.004}
```

**`version_results.jsonl`**: `{"case_id", "action", "passed": true, "note": "…"}`, written by the versioning test runner.

**`cost_log.csv`**: `stage, doc_id, cost_usd`, one row per paid call.

## What the report shows

- **Parsing:** pass rate, right lane, primary picked right, pass rate per edge case, twin CER
- **Classification:** macro F1 and the weakest kinds
- **Extraction:** precision, recall and F1 per field (silver and gold), quotes found, values sent to review
- **RAG, per route:**
  - right route
  - Recall@10 and nDCG@10
  - answer right
  - list recall and precision
  - not-found right
  - asked the user
  - org leaks: **must be 0**
  - bad citations
  - latency
  - cost
- **Versioning:** pass or fail per case
- **Cost:** per stage and per file
