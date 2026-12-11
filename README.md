# Legal document intelligence: an agentic pipeline for 100,000 legal files

A working prototype of a system that reads a large, mixed corpus of legal files, decides for itself which metadata matters for each kind of document, extracts it with proof, and answers questions with checked citations. It runs end to end on a 5,007-file sample (court judgments, statutes, gazette notices, SEC exhibits and case summaries from India, the UK, the EU and the US). Every stage writes measurable output, every number below comes from a logged run, and every paid call is costed, so the same pipeline can be projected to 100,000 files.

| Read this | For |
| --- | --- |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | the production design (100,000+ files, AWS) |
| [Section 7](#7-prototype-vs-production-design) below | where this prototype differs from that design, and why |
| [`docs/WALKTHROUGH.md`](docs/WALKTHROUGH.md) | a 10-minute demo script for the web UI |
| [`eval/reports/latest.md`](eval/reports/latest.md) | the full eval report the numbers come from |
| [`out/schema_decisions.md`](out/schema_decisions.md) | every schema decision the agent proposed and why code kept or rejected it |

---

## 1. Results at a glance

Tuning used the **dev** split only; every score below is on the held-out **test** split. Paths and file names are never shown to a model; they are used only afterwards, as labels to grade against.

| Stage | Result |
| --- | --- |
| **Parse** | 4,133 of 4,171 primary files pass (99.1%); right parser lane 100%; right primary copy 100%; 2,650 scanned pages queued for OCR |
| **Classify** (kind of document, path hidden) | accuracy 93.4%, macro F1 0.81 over 60+ kinds |
| **Extract** (IDs and dates vs labels the model never saw) | **F1 95.3%** on 1,304 labelled values; dates 96–99%, statute year and number 99%, legislation type 99% |
| **Extract** (proof) | 100% of 10,298 stored values carry a quote that is found in the file; 1 value sent to review |
| **Answer**: listing questions ("which files…") | right route 100%; list recall 94%, precision 98% |
| **Answer**: one-file questions | 36 of 45 right (80%), hand-graded ([details](eval/reports/rag_route2_handgrade.md)) |
| **Answer**: stored-field questions | 53% right on fields that are extracted (see section 5 for why lower) |
| **Answer**: search questions | right route 100%; Recall@10 63%, nDCG@10 53% |
| **Answer**: made-up IDs ("not found") | 15 of 15 correctly say "not found" |
| **Isolation** (org A asks about org B's files) | **0 leaks** in 450 citations; but 47% of those questions got a confident answer from a lookalike file in the asker's own org |
| **Citations** | 441 of 450 quotes found in the cited file; the rest are dropped by the citation check before the user sees them |
| **Cost and speed** | $0.016 per question; p50 8.8 s, p95 36 s |

---

## 2. What it does

```
 Files (S3, read in place)                                                   user question
        │                                                                          │
        ▼                                                                          ▼
 STAGE 1  PARSE                     STAGE 2  METADATA                   STAGE 3  ANSWER (/ask)
 ───────────────                    ─────────────────                   ──────────────────────
 real file type from bytes,         classify the kind                   answer cache (org + query + index ver.)
 safe unzip, PDF repair,            (embedding kNN vote → LLM)          router: one small-model call
 one parser lane per type                 │                               entities, filters, scope,
 per-page text-layer test                 ▼                               query rewrite + keywords
   → good pages: text                field list = core                  metadata filter in Postgres (org only)
   → bad pages: OCR queue              + family template (people)         exact → normalised → fuzzy
 canonical JSON with block             + type changes (agent, tested)            │
 ids, pages and offsets                   │                             ┌─── one file ───┬─── many files ───┐
        │                                 ▼                             stored field?    find?        check all?
        │                           extractor (no tools):               yes: SQL value   hybrid RAG   one call per
        │                           value + verbatim quote + page        + proof quote   BM25+HNSW    file; cost
        │                           code checks: quote found,           no: read file    → RRF        estimate first
        │                           format, date order,                                  → rerank 50→8  over 200 files
        ▼                           publisher agreement → review                         → parent chunks
 chunk (parent-child, by structure)       │                                     │
 embed children → OpenSearch              ▼                             answer agent: every claim cites file/page/quote
 docs-v1 behind alias docs-live     Postgres: values + quotes,          citation check in plain code
                                    versioned schemas, review queue     → cited answer, or "not found"
```

Orchestration stands in for AWS Step Functions Distributed Map: a process pool runs child runs of 200 files with resumable run state and a failure threshold.

---

## 3. Deciding which metadata fields matter

This is the core problem: the document kinds are mixed and the right fields differ by kind. A contract has no judges; a judgment has no governing law. The design is deliberately simple.

**People set the base, the agent proposes changes with proof, code decides.**

### Three layers
| Layer | Written by | Example |
| --- | --- | --- |
| **Core** (every file) | people | title, document date, jurisdiction, issuing body, language |
| **Family template** (6 families) | people, once | judgment: court, case number, parties, judges, decision date, outcome, acts cited |
| **Type changes** (per kind) | the type agent, tested on data | UK Supreme Court: + `neutral_citation`, − `outcome`; US federal courts: + `docket_number` |

The six families are judgment, case summary, statute, notice, contract and filing; about 60 kinds map onto them by a fixed rule ([`conqr/schemas.py`](conqr/schemas.py)). The templates ([`conqr/data/family_templates.yaml`](conqr/data/family_templates.yaml)) were written from what the publishers themselves record (UK legislation's CLML metadata, EDGAR filing headers, eCourts case records, UKSC case pages, Gazette of India mastheads): if the official source tracks a field, users need it.

### What "important" means, so an agent can test it
A field is important for a kind if it **identifies the document or users filter by it**, it **appears in most files of that kind**, and it **can be quoted from the text**. Fields users need but the text rarely prints (the Indian CNR number is printed in 14 of 251 judgments; the SEC form type in 8% of exhibits) are marked **publisher fields**: they come from the publisher's record at ingest, not from a model.

### The type agent ([`pipeline/type_agent.py`](pipeline/type_agent.py))
A plain Python tool loop around Gemini; our code runs every tool.
- **Input:** the family template, the field dictionary, 2–3 approved schemas from other families as examples of a good schema, publisher hints, and sample files of the kind.
- **Tools:** `get_samples`, `read_doc`, `test_changes`, `submit_changes`.
- **Output:** only the difference from the template: *add* a field (with a proof quote from a real file) or *drop* one (with evidence).
- **Test:** every proposal is extracted from 20 unseen dev files **twice, independently**, measuring fill rate, quotes found, and agreement between the two runs.
- **Code decides:**
  - an add is kept only with fill ≥ 50%, quotes found ≥ 90%, agreement ≥ 80%, and a proof quote that is really in the cited file;
  - a drop is kept only if fill < 20% and the field is not required.
  - Dropping a required field always needs a person.
- **Small kinds:** kinds with fewer than 20 dev files keep their family template.

**Outcome:** the agent ran on 19 kinds and made 34 proposals; code accepted 27 and rejected 7. Each decision is logged with its numbers in [`out/schema_decisions.md`](out/schema_decisions.md), and each kind has a full transcript in `out/schema_runs/types/`. Examples:

| Kind | Decision | Why |
| --- | --- | --- |
| UK Supreme Court | + `neutral_citation` ([2024] UKSC 23) | fill 100%, quotes 100%, agreement 100% |
| US federal courts | + `docket_number` (3:26-cr-00844-LR) | fill 70%, quotes 100%, agreement 86% |
| UK Statutory Instruments | + `subject` (ROAD TRAFFIC); − `long_title` | subject 95% filled; long title 15% |
| CFR volumes | − `number`, − `year` **rejected** | required fields: only a person can drop them |

### What the checks caught
The agent's numbers exposed a real bug. List fields (parties, judges, acts cited) were being thrown away because the model answered them as one object per item. Acting correctly on the data it saw, the agent had proposed dropping `judges` for US Supreme Court opinions. The validator now merges per-item answers, and each item's quote must still be found. The affected kinds were re-run: Indian High Court `parties` went from 0% to 90%, `judges` to 100%. The logs from before the fix are kept in `out/schema_runs/types_buggy/`.

### Extraction with proof ([`conqr/extract.py`](conqr/extract.py))
1. Publisher fields are filled first, with no model call.
2. The model reads the opening pages plus the end of the last page, where signatures and dates sit. It has no tools, and the document is data inside tags.
3. Every value comes back with a verbatim quote and a page number. No quote, no value.
4. Code then checks every value:
   - the quote is in the text;
   - the format is valid (dates, numbers, enums, IDs);
   - dates are in order (a start date before an end date);
   - the value agrees with publisher metadata.
5. A field that fails is retried once with more thinking, then goes to the review queue.

### Trust, measured four ways
1. **Silver labels:** IDs and dates the file path gives away, which the model never sees (F1 95.3%).
2. **Quote checks:** 100% of stored values quote the file. A second check that the value really follows from its quote gave 94.4% on an earlier extraction run; most misses were jurisdiction inferred from the court name.
3. **Self-agreement:** a second, independent extraction agreed with the first on 97.7% of values (also measured on the earlier run).
4. **Human audit** for free-text fields such as parties and governing law, where nothing else measures correctness. `scripts/audit_sheet.py` samples 150 values with their quotes; a person marks each one (about 45 minutes), and `--score` gives precision per field with 95% intervals.

---

## 4. Answering questions (`/ask`)

[`conqr/ask.py`](conqr/ask.py), served by [`api/app.py`](api/app.py). Every answer carries a `trace` of the steps it took. The web UI shows that trace.

1. **Answer cache.** The key is org + normalised question + index version. A hit needs no model call, and a re-index invalidates it.
2. **Router.** One small-model call returns:
   - the entities (case number, party, court, act, dates, kind);
   - the scope (one file or many) and the intent;
   - a **query rewrite**: a self-contained search query plus exact keywords.

   The stored court and ministry names of the user's org are in the router's prompt, so it maps "Patna HC" to the exact stored value.
3. **Metadata filter in Postgres, inside the user's org.**
   - Names match exact first, then normalised, then fuzzy. A fuzzy name must share most of its words, so "High Court" alone never matches every high court.
   - Case numbers also match on digits only, so "Cr.Misc. 2074/2012" matches "Criminal Miscellaneous No.2074 of 2012".
   - Each answer records how its names matched.
4. **Gate 1: one file or many?** A one-file question with several matches asks the user to choose.
5. **One file.** A stored field answers from SQL with its proof quote and no model call. Otherwise the file is read: whole if small, searched inside if huge.
6. **Many files.**
   - *Find:* hybrid search (BM25 + vectors, fused with RRF), a listwise rerank of 50 chunks down to 8, then their parent sections.
   - *Check all:* one call per file, capped. Over 200 files it returns a cost estimate first.
7. **Answer agent.** It answers only from the passages it was given, and every claim cites file, page and quote.
8. **Citation check, in plain code.** Each quote must be found in the cited file, and that file must be in the user's org and among the files given. Claims that fail are dropped. If none remain, the answer is "Not found in the documents."

**Guardrails:**
- The org filter is applied in code on every SQL and search query, never by a model.
- No model writes SQL.
- Document text is always data, never instructions.
- Extractors get no tools.
- Each question has a step limit and a timeout.
- Every question is audit-logged and every paid call is cost-logged.

### Chunking and the index
Parent-child chunking that follows the document's structure ([`conqr/chunk.py`](conqr/chunk.py)):
- **Children (about 250 tokens)** are what gets searched.
  - They are built from whole paragraphs and never cut mid-paragraph.
  - Each carries a context header (`kind | title | section`) that is embedded with it.
- **Parents (up to about 2,000 tokens)** are whole sections. The answer agent reads them, so it sees the full reasoning rather than a fragment.
- **Overlap (about 40 tokens)** is used only when one paragraph is longer than a child.
- Every chunk carries `org_id`, `doc_id`, version, kind, page range and character offsets, so a citation can be checked against the source. Extracted files also carry their main metadata (title, date, jurisdiction, court, case number, year) under `meta.*`.
- Files over 1M characters are BM25-only (Federal Register issues, CFR volumes, US Code titles: few files, but about 70% of all text). Exact terms carry search there, and it cuts embedding cost for the sample from $17 to $4.60.

The index holds 534,131 child chunks and 73,747 parents:
- the children are in `docs-v1`, behind the alias `docs-live`, so a re-index can be switched in one step;
- the parents are in `docs-v1-parents`.

---

## 5. What the answer eval shows (and what to fix next)

The 250 eval questions are built from the test split ([`eval/build_cases.py`](eval/build_cases.py)). The failures were analysed but **not tuned on**, because they come from the test split.

1. **"Asks the user" too often.**
   - Many SEC exhibits share generic titles ("SUBSCRIPTION AGREEMENT", "CREDIT AGREEMENT"). A question naming only that title really is ambiguous, and asking is the right behaviour.
   - In a few cases, though, a clear exact match was outvoted by weak fuzzy candidates. The ambiguity gate should prefer a clear winner.
2. **Isolation: no leaks, but over-confident.**
   - When org A asks about org B's file, no citation ever comes from org B.
   - But in about half of those questions the system answered from a lookalike file in org A ("Separation Pay Agreement" matched a file titled "AGREEMENT").
   - Fix: require a minimum title similarity before answering from a stored field, and say "not found" below it.
3. **Stored-field questions about fields not stored.** 17 of the 60 questions ask for publisher fields (SEC form type, CNR number) or a field the type agent dropped. Without publisher data these correctly come back "not found". On fields that are stored, 53% are right; most misses are the ambiguity gate from point 1.
4. **Search recall (63% Recall@10).** The search questions use a rare phrase from one file, and the long tail of BM25-only giant files competes with them. Next steps: a cross-encoder reranker in place of the listwise LLM rerank, and per-kind boosts.

---

## 6. Scaling to 100,000 files

Every stage logs per-file time, bytes, tokens and cost (`out/perf/timings.jsonl`). `scripts/project_100k.py` fits time per file per source and projects it to 100,000 files ([`out/perf/projection_100k.md`](out/perf/projection_100k.md)).

| | Sample (5,007 files) | 100,000 files (projected) |
| --- | --- | --- |
| Parse | 29.5 min on 8 processes, bound by the network (4.2 MB/s) | about 5.7 CPU-hours; about 2 min of wall time at 200 workers reading S3 at 500 MB/s |
| Pages / OCR pages | — | about 795,000 pages, about 21,000 OCR pages, about $43 of OCR |
| Extraction | $0.0053 per file (logged) | about $530 synchronous; about half that through a batch API |
| Embedding | $4.56 for 2,955 files | about $155 |
| Schema agent | about $0.70 per kind, once | grows with the number of kinds, not files |
| Questions | $0.016 each | the same; cached repeats are free |
| Parsed JSON | 643 MB | about 4.5 GB |

---

## 7. Prototype vs. production design

[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) is the production design. The prototype keeps its interfaces, but some parts are stand-ins or not yet built:

| Production design | In this prototype |
| --- | --- |
| Step Functions Distributed Map, SQS | process pool with child runs of 200, a run-state table for resume, a failure threshold |
| S3 copy of the corpus | read in place from S3 over presigned links |
| Self-hosted embedding, reranker and extractor; frontier models for agents | Gemini API: `gemini-embedding-001` (768 dims) and `gemini-3.8-flash` (low thinking for routine roles, high for agents and the answer writer) |
| Batch API for extraction | synchronous calls with bounded concurrency (same prompts) |
| Mistral OCR batch, then a fallback | scanned pages are queued page by page with a cost estimate, but not OCR'd |
| **Types found by clustering** (HDBSCAN, then an LLM names each cluster, then a person confirms) | **not built**: types come from a classifier trained on labelled dev files (kNN vote on embeddings, LLM for weak votes) |
| New file → nearest type centroid | kNN vote over labelled files |
| Grouping copies by content (hash + near-duplicate) | grouped by the corpus index; the main copy is chosen by rule (revised legislation over original, HTML over its PDF twin) |
| Type agent tested on 30 files, 5 rounds, can make a field optional | 20 files, 3 rounds, add and drop only |
| A person approves every brand-new type | a person is needed only to drop a required field |
| Few-shot examples at extraction | built (`conqr/fewshot.py`, `--fewshot`) but off in the reported numbers |
| Versioning: new version, pointer flip, background re-extraction | designed, not run |
| Managed Postgres and OpenSearch | Postgres 16 and OpenSearch 2.19 in Docker |

---

## 8. Web UI

React + TypeScript (Vite), served by the API at `http://localhost:8000`. It has four screens:

1. **Ask:** ask a question and get cited answers. Clicking a citation opens the page with the quote highlighted, and a timeline shows each step the system took.
2. **Schema decisions:** the family templates and every per-kind change, each with its proof quote, its numbers and the rule that decided it.
3. **Documents:** search your org's files and see every extracted field with its quote. Clicking a field highlights it in the text.
4. **Results:** the eval numbers, spend by stage and the 100,000-file projection.

An org switch in the header shows isolation at work. `VITE_MOCK=1 npm run dev` runs the UI on recorded data with no backend.

---

## 9. Running it

### Setup
```bash
docker compose up -d                       # Postgres :5433, OpenSearch :9200
uv sync
cp .env.example .env                       # fill DATA_ROOT, GEMINI_API_KEY
uv run python scripts/check_setup.py       # checks DB, OpenSearch, key, data root
uv run python scripts/seed_files.py        # sample rows → files table
```

### Pipeline, in order
```bash
# Stage 1: parse (resumable; --retry redoes temporary errors)
uv run python pipeline/run.py --run-id parse-1
uv run python scripts/ocr_estimate.py                      # OCR queue size and cost

# Stage 2: classify, schemas, extract
uv run python pipeline/classify.py                         # path hidden; tunes on dev, scores test
uv run python -c "from conqr import schemas; print(schemas.install_templates())"
uv run python pipeline/type_agent.py --all                 # per-kind changes → out/schema_decisions.md
uv run python pipeline/extract.py --split test             # → out/metadata.jsonl

# Stage 3: index and answer
uv run python pipeline/index.py --estimate                 # chunk counts and embedding cost, no calls
uv run python pipeline/index.py
uv run python scripts/enrich_chunks.py                     # metadata onto chunks (no model calls)
uv run python eval/build_cases.py rag --parsed $DATA_ROOT/parsed --metadata out/metadata.jsonl
uv run python pipeline/answer_eval.py                      # → out/rag_answers.jsonl
```

### App
```bash
cd web && npm install && npm run build && cd ..
uv run uvicorn api.app:app --port 8000                     # open http://localhost:8000
```

### Evaluation
```bash
uv run python eval/run_eval.py --parsed $DATA_ROOT/parsed  # → eval/reports/latest.md
uv run python scripts/extraction_trust.py --agree-sample 40
uv run python scripts/audit_sheet.py                       # human audit sheet; --score after marking
uv run python scripts/project_100k.py                      # → out/perf/projection_100k.md
uv run python tests/test_ask.py && uv run python tests/test_api.py   # no model calls
```

**Cost control:**
- Every paid call is priced from `config.yaml` and written to `cost_log`.
- Any run stops on its own at `cost.max_usd_per_run`.
- Embedding calls are throttled to stay under the per-minute limits.

Example:
```bash
curl -s localhost:8000/ask -H 'X-Org-Id: org_a' -H 'Content-Type: application/json' \
  -d '{"question": "What is the order date of Criminal Miscellaneous No.4906 of 2012?"}'
```

---

## 10. Repository map

| Path | What it is |
| --- | --- |
| `conqr/` | core library: `intake`, `parsers`, `normalise` (Stage 1); `schemas`, `extract`, `publisher`, `fewshot` (Stage 2); `chunk`, `search`, `ask` (Stage 3); `llm`, `costlog`, `perf`, `db` |
| `conqr/data/family_templates.yaml` | the hand-written core and family templates |
| `pipeline/` | runnable stages: `run.py` (parse), `classify.py`, `type_agent.py`, `schema_agent.py` (earlier from-scratch agent, kept for comparison), `extract.py`, `index.py`, `answer_eval.py` |
| `api/` | FastAPI: `/ask`, `/docs/search`, `/doc`, `/schemas`, `/results`, `/health` ([`docs/API.md`](docs/API.md)) |
| `web/` | the React UI |
| `scripts/` | setup, OCR estimate, 100k projection, trust report, audit sheet, chunk enrichment |
| `eval/` | cases, metrics, harness and reports |
| `db/schema.sql` | the Postgres schema (every table carries `org_id`) |
| `config.yaml` | every threshold, batch size, model name, price and cost cap |

## 11. Known limits
- **Free-text field correctness** (parties, court, governing law) is quote-backed but not yet checked by a person. The audit sheet is ready for that.
- **CNR numbers and SEC form types** need publisher data (the eCourts record, the EDGAR index), because the text rarely has them.
- **Classification:** the weakest kinds differ only by origin (India Code notification vs Gazette notification), which the text alone barely shows.
- **OCR** is queued but not run (235 files), so those files have no text yet.
- **Answering:** the ambiguity gate and the minimum match score need work (see section 5).
- **Huge files** can be searched by keyword only.

## Data and secrets
- Corpus files live under `$DATA_ROOT` and are never in the repository.
- The presigned-link CSV and `.env` are git-ignored, and links are never printed or logged.
