# Architecture (text version of the diagrams doc)

Source of truth for building. The diagrams live in the Claude Doc "Conqr Document AI — Architecture Diagrams"; this file says the same thing in words.

**Prototype model and data decisions (10 Dec 2026).** These replace the model names below wherever they differ:
- Self-hosted Qwen (embedding, reranker, Qwen3.5 extractor) → Gemini API: a Gemini embedding model, and Gemini Flash for classification, extraction and query planning.
- Claude Sonnet (schema agent, answer writer) → Gemini 3.1 Pro. Prompt caching → Gemini context caching.
- Haiku batch → Gemini Flash in batch mode.
- Files are read from S3 in place through presigned URLs. Pages that fail the text-layer test go to an `ocr_queue` table (one row per page) and are OCR'd later in one Mistral batch; the result becomes v2 of the file through the normal version flip.
- Production note: legal text now leaves our account for Google's API. Production can run the same interfaces on Vertex AI in-region or on self-hosted models.

Exact model IDs are in `config.yaml`.

## End to end

1. **Sources.**
   - S3 is read in place, with no copy.
   - Google Drive (changes API), SharePoint (Graph delta query + webhooks) and an upload API go through a **connector service**. It fetches each file and its permissions, keeps a raw copy in S3, and tags it with `org_id`.
2. **Ingest queue (SQS).** It receives new, changed and deleted files from S3 events, Drive changes and the Graph delta, plus a nightly reconcile against S3 Inventory. A batcher (Lambda) starts a run every few minutes, or as soon as N files are waiting.
3. **Orchestrator 1** is AWS Step Functions Distributed Map, with 200 files per child run as a starting value. Inside each child run: Stage 1 Parse → Stage 2 Metadata → Index.
   - The models these stages call: OCR (Mistral OCR 4.1 → OCRia-1), the classifier (Qwen3 on vLLM), the extractor (Haiku batch or self-hosted Qwen3.5), and the schema agent (once per type).
4. **Stores:**
   - S3: normalised JSON per version
   - Postgres: metadata, run state, versions, audit
   - OpenSearch: BM25 + vectors, behind a live alias
5. **Orchestrator 2** answers questions and only reads:
   1. API Gateway (SSO → the user's org)
   2. answer cache (per org, versioned)
   3. query planner
   4. routes 1–4
   5. answer writer
   6. citation check
   7. cited answer
6. **Across everything:**
   - org isolation: `org_id` on every file, row, chunk and cache key, filtered in code on every query
   - audit log
   - KMS encryption
   - traces plus cost per file and per query
   - eval sets per stage
   - versions everywhere

## Stage 1: Parse (one child run of 200 files)

1. **Intake.**
   - Idempotency key = org + file SHA-256 + pipeline version; a key already seen is skipped.
   - The real file type is read from the bytes.
   - Unzip with size, count and depth limits.
   - Re-download if the size doesn't match.
2. **Family + primary.** Group the renditions of one document.
   - Legislation: the revised XML is primary; the original is kept as a dated version; manifests go to Postgres and aren't parsed.
   - UKSC: the HTML judgment is primary; the PDF is its twin.
   - EDGAR: a family is one filing, and each exhibit is its own document.
3. **Repair.** pikepdf rebuilds broken PDFs, empty passwords are unlocked, and very large PDFs and Federal Register issues are split.
4. **Route by real type:**
   - PDF: text-layer test per page; good pages go to PyMuPDF
   - DOCX/XLSX: from connectors
   - HTML: to markdown
   - XML: lxml on CLML
   - JSON: field map
5. **OCR only for pages that fail the text-layer test.**
   - Mistral OCR 4.1 batch ($2 per 1,000 pages, confidence per page and per block).
   - A low score sends the page or table block to OCRia-1.
   - Still low → review queue.
6. **Normalise.** One JSON per file version, with pages, blocks, tables and character offsets. Repeated headers, page numbers and stamps such as WEB COPY are removed.
7. **Parse checks.**
   - Per page: 200+ characters, under 5% junk, 70%+ real words.
   - Cross-checks: legislation XML vs PDF, UKSC HTML vs PDF.
   - A second extractor (pypdfium2) on a sample.
8. **Results:**
   - pass → JSON to S3, state = parsed, and Stage 2 gets the pointer
   - temporary error → retry with backoff
   - permanent error → failed list with the reason
9. **Guardrails:** parsers run in Fargate with no network, size cap per file, zip-bomb limits, no macros or scripts executed.

All thresholds are starting values, tuned on the dev split.

## Stage 2: Metadata intelligence

**Schemas are layered:** core fields (every file) → family schema (judgment, contract, statute, notice, filing) → type fields.

**Schema agent (once per document type).**
- **Trigger:** the unknown-type queue, or the first corpus run.
- **Harness:** a strong LLM in a plain Python tool loop. Its tools:
  - `get_samples(type, 20)`
  - `read_doc(id)`
  - `find_similar_schemas()`
  - `test_schema(schema)` on 30 unseen files: fill rate and quotes found
  - `submit_schema` (saves a draft only)
- It loops at most 5 rounds.
- **Needs a person** when the type is brand new, a required field is often empty, a quote isn't found, or two runs disagree. Otherwise code publishes the schema automatically.
- **Registry:** versioned (v1, v2 …). The model never publishes.
- **A new field found on a new type** is tested on 30 files of each sibling type. If it's found there too, the sibling schemas get a new version and only that field is backfilled. Fields still being backfilled are marked `pending`, not `absent`.

**Every file:**
1. **Decide the type.**
   - Path label if present.
   - Otherwise Qwen3-Embedding-0.6B shortlists 5 types and Qwen3-Reranker-8B scores them.
   - Unsure → an LLM reads more pages.
   - Still unsure → unknown-type queue.
2. **Pick the field list:** core + family + type, latest version.
3. **Extract with proof.**
   - Publisher fields are filled first, with no model call.
   - The model sees only the pages that hold the fields.
   - Every value comes with its quote and page.
   - Model: Haiku batch or self-hosted Qwen3.5-35B-A3B, chosen on our eval.
4. **Validate:**
   - quote found in the text (fuzzy match)
   - formats: dates, amounts, case numbers
   - cross-field checks: start ≤ end, principal ≠ balance
   - the same field with two values in one file → review
   - agreement with publisher metadata
5. **Results:**
   - pass → Postgres (one row per value + JSON snapshot + versions)
   - fail → retry with a stronger model → review queue
6. **Guardrails:** text is sent as data, the extractor has no tools, a token cap per file, `org_id` on every row.

## Stage 3: RAG and answering

1. **API Gateway:** SSO gives the user's org, plus a rate limit.
2. **Answer cache.** Key = org + query + filters + index version. A hit returns the answer with no model call.
3. **Query planner.** One call to a small model, which returns JSON: intent, entities (case number, party, court, act, dates), filters, and whether it needs one, many or all files.
4. **Resolve entities** in Postgres, inside the user's org. If several files match, ask the user.
5. **Routes:**
   1. **Metadata fact:** SQL on the field; the answer is the stored value plus its proof quote; no document read.
   2. **One file:** if small, the whole text, prompt-cached; if huge, search inside that file only.
   3. **Across files:** filters → BM25 + HNSW → RRF → reranker (top 50 → best 8) → parent chunks.
   4. **All matches:** SQL narrows the set; a reader sub-agent per file, then merge; asynchronous if large.
6. **Answer writer:** Claude Sonnet. It writes only from what was retrieved, and every claim cites file, page and quote. Route 1 can use a template instead.
7. **Citation check (code).** Each claim must match a retrieved quote from a file in the user's org. Otherwise the answer is "not found in the documents".
8. **Cost:**
   - cheapest route first
   - a small model plans, and Sonnet only writes
   - prompt caching (cache hits are 5% of the input price on Sonnet 5.5)
   - exact answer cache
   - a semantic cache only when the extracted entities match exactly
   - the reranker reads 50 chunks, the writer the best 8
9. **Guardrails:**
   - the org filter is applied in code
   - the model never writes SQL
   - max steps and a timeout per question
   - file text is data, never instructions
   - every query is audit-logged

## Updates and versioning

- **Per file.** A change arrives (S3 events, Drive changes, SharePoint delta, nightly reconcile) → ingest queue → batcher → "what changed?":
  - Same key → skip.
  - Deleted or access removed → hidden from search at once.
  - New or changed → a version row with v2 = processing.
- **Two lanes:** a fast lane for small updates, and a backfill lane for bulk drops, which never blocks the fast lane.
- **v2 is processed invisibly:** Stage 1 → Stage 2 → Index, every output tagged v2.
- **When all checks pass,** one Postgres transaction sets `active_version = v2`:
  - search drops hits that aren't the active version
  - cached answers that cite v1 are dropped
- **If v2 fails,** v1 keeps serving and an alert is raised.
- **Pipeline-wide changes** (new embedding model, chunker or schema):
  1. build v2 beside v1, with no re-parse or OCR
  2. write new files to both v1 and v2
  3. run the eval set on both
  4. switch the OpenSearch alias
  5. keep v1 for rollback

## Improvements after v1 (not in the prototype)

- Per-user and per-group permissions from Drive and SharePoint
- Distilling extraction into a small fine-tuned Qwen
- A search study: embedding model, chunk sizes, hybrid weights
- A citation graph between judgments, statutes and amendments
- Concurrency that adapts to rate limits
- Word tracked changes kept as separate layers
