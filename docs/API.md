# API contract (backend for the web UI)

Base URL `http://localhost:8000` (`uv run uvicorn api.app:app --port 8000`). The built React app (`web/dist`) is served at `/` by the same server; use hash routing in the UI (`/#/schemas`), because `/schemas` and `/results` are API paths. CORS allows the Vite dev server on `http://localhost:5173`.

**Org:** endpoints that return documents need the header `X-Org-Id: org_a | org_b`. Missing or unknown org → `403`. A document outside the caller's org → `404`, the same as a document that does not exist. In production the gateway sets the org from SSO; the client cannot choose it.

## `GET /health`
`{"ok": true, "indexed_chunks": 12345, "index_version": "docs-v1"}`

## `GET /orgs`
`[{"org_id": "org_a", "files": 2432}, {"org_id": "org_b", "files": 1739}]`

## `POST /ask` (header `X-Org-Id`)
Body `{"question": "..."}` (1–2000 characters).
```json
{"route": "metadata_fact | one_file | search | list_all | ask_user",
 "answer": "order date: 2012-01-12 (in \"...\")",
 "citations": [{"doc_id": "raw/...pdf", "page": 1, "quote": "..."}],
 "not_found": false, "asked_user": false, "retrieved": ["doc_id", "..."],
 "latency_ms": 2900, "cost_usd": 0.0021, "cache_hit": false, "error": null,
 "plan": {"scope": "single", "intent": "fact", "field": "order_date", "entities": {...},
          "search_query": "...", "keywords": "..."},
 "filter": {"case_number": "exact | digits | fuzzy>=90 ... | text", "court": "fuzzy>=85 (3 values, best 100)"},
 "trace": [{"step": "cache", "ms": 4, "detail": {"hit": false, "index_version": "docs-v1"}}, ...]}
```

**`trace` steps, in this order** (a step is present only when the path used it):

| step | detail |
| --- | --- |
| `cache` | `hit`, `index_version` |
| `router` | `scope`, `intent`, `field`, `entities`, `search_query`, `keywords` |
| `filter` | `how` (match type per entity), `candidates` (int, or null = no filter), `sample` (≤ 10 doc_ids) |
| `gate1` | `decision`: `one_file` \| `many` \| `ask_user` \| `no_match_search`; `reason` |
| `gate2` | `decision`: `stored_field` \| `read_file` \| `search_in_file` \| `find` \| `check_all` \| `list_metadata`; `reason` |
| `retrieval` | `hits` (top 20: `doc_id`, `page`, `bm25_rank`, `vector_rank`, `rrf`), `reranked` (best 8: `doc_id`, `page`, `score`, `rerank_pos`) |
| `answer` | `claims` (int) |
| `citation_check` | `kept` (int), `dropped` (`[{doc_id, reason}]`) |
| `total` | `cost_usd`, `latency_ms`, `model_calls` |

`ms` is the time since the previous step. A cache hit returns `cache {hit: true}`, then the stored steps with `detail.cached = true`, then `total` with cost 0. Errors add a `stopped` or `error` step before `total`.

"Check every file" over `rag.check_all_confirm_over` (200) files does not run: it returns `route: list_all`, `asked_user: true` and an answer with the cost estimate (files × measured cost per file), per the architecture.

## `GET /docs/search?q=&limit=20` (header `X-Org-Id`)
Matches the doc_id/file name, the kind, or the stored title (fuzzy), inside the org. Empty `q` → a spread of 20 files.
`[{"doc_id": "...", "title": "...", "kind": "Indian High Court judgment / order", "family": "judgment", "n_pages": 3}]`

## `GET /doc/{doc_id}` (header `X-Org-Id`)
```json
{"doc_id": "...", "org_id": "org_a", "kind": "...", "family": "judgment",
 "schema_version": "judgment-v1", "current_schema": "judgment-v2+type-v2", "n_pages": 3,
 "fields": [{"name": "case_number", "layer": "core | family | type | older schema", "value": "...",
             "quote": "...", "page": 1, "status": "ok | review | absent | not extracted", "source": "model | publisher"}],
 "pages": [{"n": 1, "text": "..."}]}
```
`schema_version` is the version the stored values were extracted with; `current_schema` is today's field list. Pages are capped at 200.

## `GET /schemas`
```json
{"core": [{"name", "type", "required", "description"}],
 "families": [{"name": "judgment", "description": "...", "fields": [...], "publisher_fields": [{"name", "source", "why"}]}],
 "types": [{"kind": "UK Supreme Court judgment", "family": "judgment", "slug": "...", "status": "agent | inherited",
            "dev_files": 45, "test_files": 27, "version": 1, "approved_by": "auto (type rules passed)",
            "decisions": [{"change": "add | drop", "field": "case_id", "proposal": {...} | null,
                           "proof": {"doc_id": "...", "quote": "..."}, "reason": "...",
                           "fill": 0.7, "quote_ok": 1.0, "agreement": 0.93, "decision": "accepted | rejected", "why": "..."}],
            "template_stats": {"court": {"fill": 0.95, "quote_ok": 1.0, "agreement": 0.9}},
            "cost_usd": 0.99, "n_tests": 3,
            "before_fix": [...same as decisions...] | null,
            "pending_rerun": false, "note": null}],
 "totals": {"cost_usd": 23.56, "accepted": 31, "rejected": 6, "agent_types": 19, "inherited_types": 44}}
```
`before_fix` holds the decisions made before the list-field fix when a re-run changed them. `pending_rerun: true` means the re-run was blocked and the decisions shown are the pre-fix ones.

## `GET /results`
```json
{"generated_at": "...", "report_run_at": "...",
 "parse": {"Primary files": 4171, "Parsed (pass)": 4133, "Routed to the right lane": 1.0, ..., "edge_cases": [{"edge_case", "files", "pass"}], "notes": [...]},
 "classify": {"Macro F1": 0.833, "Accuracy": 0.934, ..., "weakest": [{"kind", "f1"}]},
 "extraction": {"per_field": [{"field", "precision", "recall", "f1", "files"}], "overall_f1": 0.794,
                "quotes_found": {"rate": 1.0, "values": 7949}, "review": 1},
 "trust": {"value_in_quote": {"ok", "total", "rate"}, "self_agreement": {"agree", "both_filled", "rate"},
           "consistency_by_field": [{"field", "values", "consistent"}], "silver_by_source": [{"field", "source", "values", "accuracy"}]},
 "rag": null,
 "ocr": {"pages": 2665, "files": 235, "est_usd": 5.33},
 "index": {"files_indexed": 1216, "primaries": 4171, "last_run": {...}},
 "cost_by_stage": [{"stage": "extract", "usd": 4.6, "calls": 1263}], "cost_total_usd": 33.9,
 "projection_100k": {"by_source": [...], "wall_time": [...], "storage": [...], "measured": [...]}}
```
Rates are fractions (0–1). `rag` stays `null` until the RAG eval has run.
