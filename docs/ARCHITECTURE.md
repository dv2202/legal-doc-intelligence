# Architecture

The production design for 100,000+ legal files. The prototype in this repository runs it on a 5,007-file sample; where the prototype differs, the note below and the README's "Prototype vs. production design" section say how.

**Prototype model and data decisions (10–11 Dec 2026).** These replace the model names below wherever they differ:
- Self-hosted Qwen and the frontier models → Gemini API: `gemini-embedding-001` for embeddings, `gemini-3.8-flash` for every model role (thinking low for routine roles, high where the design says "frontier" or "stronger"). Prompt caching → Gemini implicit caching.
- Batch API → synchronous calls with bounded concurrency in the prototype (same prompts; the batch path halves cost in production).
- Files are read from S3 in place through presigned URLs. Pages that fail the text-layer test go to an `ocr_queue` table (one row per page) and are OCR'd later in one Mistral batch; the result becomes v2 of the file through the normal version flip.
- Production note: legal text leaves our account for Google's API. Production can run the same interfaces on Vertex AI in-region or on self-hosted models.

- Type agent in the prototype: tested on 20 unseen files, at most 3 rounds, changes are add and drop (no "make optional"). Kinds with fewer than 20 dev files keep their family template.
- Types in the prototype come from a classifier over labelled dev files (kNN vote on embeddings, LLM for weak votes); the HDBSCAN discovery in 2a is not built. Copies are grouped by the corpus index, not by content (Stage 1 step 5 is not built).

Exact model IDs are in `config.yaml`.

## End to end

```
Sources (S3 now, Google Drive and SharePoint later)
  -> Connector service: reads each file from its source on demand, with its permissions. No copy is kept.
  -> Ingest queue (SQS) -> batcher -> Orchestrator 1 (Step Functions Distributed Map, child runs of 200 files)
       Stage 1  Parse            -> normalised JSON per version in S3
       Stage 2  Metadata         -> Postgres (types, schemas, values with quotes, versions, audit)
       Index                     -> OpenSearch (BM25 + vectors) behind a live alias
  -> Orchestrator 2 (read only): question -> cited answer
```

- Every row in every store carries `org_id`. The org filter is added in code, never left to the model.
- S3 files are read in place. Drive and SharePoint files are read through the connector when needed.
- Change feeds: S3 events, the Drive changes API, SharePoint Graph delta + webhooks. A nightly job reconciles against S3 Inventory to catch anything the feeds missed.

## Stage 1: Parse (one child run of 200 files)

1. **Intake**
   - Idempotency key = org + file hash + pipeline version. Seen before → skip.
   - Real type comes from the bytes, not the extension.
   - Safe unzip (size and depth limits, no path escapes). Size mismatch → download again.
   - Manifests and case pages are data, not documents: they go to Postgres.
2. **Route by real type** into one lane:
   - PDF: repair broken files with pikepdf, split very large ones, then a text-layer test per page.
   - DOCX / XLSX, HTML → markdown, XML (lxml, CLML for UK legislation), JSON (field map).
3. **OCR only the scanned pages.** Mistral OCR 4.1 batch first (page and block confidence). Weak pages go to OCRia-1.5 through LlamaParse. Still weak → review queue.
4. **Normalise** to the canonical JSON (pages, blocks, tables, publisher metadata) and run parse checks (text present, page count matches, no garbage characters, tables kept).
   - Pass → S3 + Postgres.
   - Temporary error → retry with backoff.
   - Permanent error → failed list with the reason.
5. **After the batch: group copies by content.** Exact hash first, then a near-duplicate check on the text. One copy becomes the main version; the rest stay as dated versions. For legislation, the revised text is the main version and the original is kept as a dated version.

File names and paths are never used to decide anything here.

## Stage 2: Metadata intelligence

Document types and schemas are not known in advance. So the system finds the types itself, decides the fields per type, then extracts with proof.

### 2a. Find the document types (once at the start, then when the new-type queue fills up)

1. Embed the first 2 pages of every file.
2. Cluster with HDBSCAN. Similar files group together; outliers stay unassigned.
3. An LLM reads 10 files per cluster and names the type ("Patna High Court orders", "SEC lease agreements (EX-10)").
4. A person confirms or merges the list.
5. Confirmed types go to the **type registry**, each with its centroid embedding.

The new-type queue is re-clustered the same way, so new kinds are picked up without a redeploy.

### 2b. Decide which fields matter (the schema agent, once per type, never per file)

**Inputs**
- The family template (about 6, written by people once: judgment, contract, statute, gazette notice, SEC filing, case summary).
- 2–3 approved schemas from other types as few-shot examples. These show the format and the level of detail.
- 20 sample files of this type. These show what this type actually contains.
- Publisher hints: metadata that came with the files.

**What it does:** compares the template with the samples and proposes only the changes: add a field, make one optional, drop one. Every change carries a quote from a real file.

**Tools** (plain Python tool loop):

| Tool | What it does |
| --- | --- |
| `get_template(family)` | the family template |
| `get_examples(k)` | k approved schemas from other types |
| `sample_files(type_id, n)` | n files of this type, spread across the cluster |
| `read_pages(doc_id, pages)` | normalised text of those pages |
| `find_quote(doc_id, text)` | fuzzy check that a quote is really in the file |
| `test_draft(draft, n=30)` | extracts with the draft on 30 unseen files, returns fill rate, quotes found, and how often two runs agree |
| `save_draft(draft)` | saves a draft. The agent cannot publish. |

**Test before trust:** the draft is tested on 30 unseen files. Not good enough → the agent fixes the fields, at most 5 rounds. Then:
- Brand-new type → a person approves or edits it.
- Revision of an existing type that passes → published by code.

The **schema registry** is versioned (v1, v2 …). Every value points to the schema version it was extracted with.

### 2c. Every file: find its type (no agent loop)

1. Nearest type: compare the file's embedding with each type centroid. Plain maths, no LLM call.
2. Weak match → a frontier model reads 2 pages and picks a type, or says none fit.
3. None fit → new-type queue (back to 2a later).

### 2d. Extract with proof

1. Fill what the publisher already gives, with no model call.
2. Send the model only the pages that hold the fields.
3. Add 2–3 approved examples of the same type to the prompt.
4. Frontier model through the Batch API (half price).
5. Every value comes back with its quote and page. No quote, no value.

### 2e. Check every value

- The quote is really in the text (fuzzy match).
- The format is right: dates, amounts, case numbers.
- Fields agree with each other (a start date before an end date).
- No field has two different values in one file, and the value agrees with publisher metadata where both exist.

Pass → Postgres with quote and page. Fail → retry with a stronger model → still failing → a person fixes it.

### How it is graded

The paths in this dataset already say what each file is. The system never sees them. They are used only afterwards, to grade:
- **Types:** map each discovered type to the path kind most of its files have, then score cluster purity and macro F1.
- **Fields:** dates, case numbers and IDs that the path or publisher metadata already give are checked against what was extracted.

## Index

- Parent–child chunks: small child chunks for search, the parent section for the answer.
- Each chunk carries `org_id`, `doc_id`, `version`, type and the main metadata fields.
- OpenSearch: BM25 + HNSW vectors, merged with RRF. Index `docs-v1` behind alias `docs-live`.

## Stage 3: RAG and answering (Orchestrator 2, read only)

1. API Gateway: SSO → the user's org.
2. **Answer cache**, keyed on org + query + filters + index version.
3. **Query router:** one small-model call, JSON out (filters, names, one file or many).
4. **Metadata filter in Postgres** with fuzzy name matching ("Patna HC" = "High Court of Judicature at Patna").
   - No match → search with no filter.
   - Several matches → ask the user which one.
5. **One file or many?**
   - **One file:** is the answer a stored field? Yes → the SQL value with its proof quote. No → fetch the whole file and give it to the agent (option B).
   - **Many files:** find, or check all?
     - Find → hybrid RAG: BM25 + HNSW → RRF → reranker, top 50 → best 8 → their parent chunks (option A).
     - Check every file → one sub-agent per file (rare).
6. **Answer agent** writes the answer and cites every claim.
7. **Citation check:** each quote must be found in a file from the user's org. Fails → drop the claim or retry.
8. Cache the cited answer and return it.

**When to read every file:** only when the question is about every file in a set and the property asked about is not a stored field. Over about 200 files, show the cost estimate first. A property people ask about often becomes a stored field.

## Updates and versioning

- **One file changes:** parse and extract into a new version. Users keep getting v1 until v2 passes its checks, then the version pointer flips.
- **Pipeline-wide change** (new OCR, new chunking, new embedder): build `docs-v2` beside `docs-v1`, write to both, evaluate, flip the `docs-live` alias, keep v1 for rollback.
- **Schema change:** new schema version; files are re-extracted in the background. Old values stay until new ones pass.
- **Deletions and access removals** apply at once: rows and chunks are removed or hidden immediately, the cache is cleared for that org.

## Running it in production

| Area | What is in v1 |
| --- | --- |
| Permissions | Org-level isolation everywhere. Per-user ACLs from Drive/SharePoint are the next step. |
| Evaluation | The graded sets in `eval/` run on every pipeline or prompt change; no flip without passing. |
| Observability | Per-file status and reason in Postgres, cost per stage in `cost_log`, traces for every agent run. |
| Capacity | Child runs of 200 files, OCR and extraction through batch APIs, rate limits per provider. |

## Improvements after v1 (not in the prototype)

- Per-user and per-group permissions from Drive and SharePoint
- Distilling extraction into a small fine-tuned Qwen
- A search study: embedding model, chunk sizes, hybrid weights
- A citation graph between judgments, statutes and amendments
- Concurrency that adapts to rate limits
- Word tracked changes kept as separate layers
