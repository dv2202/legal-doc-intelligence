# Architecture

The production design for 100,000+ legal files. The prototype in this repository runs it on a 5,007-file sample; where the prototype differs, the note below and the README's "Prototype vs. production design" section say how.

## End to end

```
Sources (S3 now, Google Drive and SharePoint later)
  -> Connector service: reads each file from its source on demand. No copy is kept.
  -> Ingest queue (SQS) -> batcher -> Orchestrator 1 (Step Functions Distributed Map, child runs of 200 files)
       Stage 1  Parse            -> normalised JSON per version in S3
       Stage 2  Metadata         -> Postgres (type registry, schema registry, values with quotes, versions, audit)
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
- 20 sample files of this type. These show what this type actually contains.
- Publisher hints: metadata that came with the files.

**What it does:** compares the template with the samples and proposes only the changes: add a field, make one optional, drop one. Every change carries a quote from a real file.

**Tools** (plain Python tool loop):

| Tool | What it does |
| --- | --- |
| `get_template(family)` | the family template |
| `sample_files(type_id, n)` | n files of this type, spread across the cluster |
| `read_pages(doc_id, pages)` | normalised text of those pages |
| `find_quote(doc_id, text)` | fuzzy check that a quote is really in the file |
| `test_draft(draft, n=30)` | extracts with the draft on 30 unseen files, returns fill rate, quotes found, and how often two runs agree |
| `save_draft(draft)` | saves a draft. The agent cannot publish. |

**Test before trust:** the draft is tested on 30 unseen files. Not good enough → the agent fixes the fields, at most 5 rounds. Then:
- Brand-new type → a person approves or edits it.
- Revision of an existing type that passes → published by code, unless it drops a required field (then a person).
- Small types: below ~50 files, build on half and test on the other half; below ~15 files, always a person, marked provisional, rerun once the type grows.

The **schema registry** is versioned (v1, v2 …). Every value points to the schema version it was extracted with.

### 2c. Every file: find its type (no agent loop)

1. Nearest type: compare the file's embedding with each type centroid. Plain maths, no LLM call. Confident = high top score with a clear lead over the second.
2. Weak match → a frontier model reads 2 pages and picks a type, or says none fit.
3. None fit → the model still names the family, the file gets that family template's fields now, and waits in the new-type queue (back to 2a later).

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
- **Deletions** apply at once: rows and chunks are removed immediately and the cache is cleared for that org.

## Running it in production

| Area | What is in v1 |
| --- | --- |
| Permissions | Org-level isolation everywhere. |
| Evaluation | The graded sets in `eval/` run on every pipeline or prompt change; no flip without passing. |
| Observability | Per-file status and reason in Postgres, cost per stage in `cost_log`, traces for every agent run. |
| Capacity | Child runs of 200 files, OCR and extraction through batch APIs, rate limits per provider. |