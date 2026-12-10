# Conqr document pipeline: Stage 1 (parse) and Stage 2 (metadata)

Designed from the actual corpus: 100,000 files, 55 GB, 9 public legal sources. See `analysis/corpus_analysis.md` for the numbers behind each decision, and `analysis/sample_summary.md` (after the sample run) for scans, pages and OCR cost.

## What the data changed

| Earlier assumption | What the corpus shows | Design change |
| --- | --- | --- |
| PDF and Word files | No Word files. PDF 45%, XML 20%, HTML 22%, JSON 10%, ZIP 2% | Six parsers chosen by real file type; Word kept only for customer uploads |
| Every PDF goes to OCR | Much of the corpus is born-digital (XML, HTML, JSON, digital PDFs) | OCR only the pages that have no usable text layer |
| Every file is a document | 14,781 files are metadata (manifests, case pages); 3,806 are other renditions of the same text | Group files into 94,141 families; parse one primary rendition; read the rest as metadata |
| Types are unknown, so classify everything | Paths give the type for almost every file (court, legislation type, SEC form and exhibit) | Path labels seed the taxonomy; AI only finds subtypes inside broad buckets |
| Metadata must come from an LLM | Manifests, case pages, ZIP metadata, JSON fields and EDGAR IDs already hold much of it | Take metadata from the cheapest reliable source first; the LLM fills the gaps |
| Evals need hand-labelling | Path labels and companion metadata are independent ground truth | Score the classifier and extractor against them, on thousands of documents, for free |

## Orchestration (unchanged from the agreed design)

- A parent Step Functions workflow reads the file list.
- Distributed Map splits it into batches of about 200 and runs up to about 50 batches at once, tuned to API limits.
- Each child workflow takes its batch through Stage 1 and Stage 2. Light steps run on Lambda, heavy ones on ECS Fargate, and model calls go through provider Batch APIs.
- A Postgres state table (behind RDS Proxy) records every document's step. A document that fails three times goes to the failed list, and its batch carries on.
- Near-duplicate grouping and indexing run once, after every batch finishes.

---

## Stage 1: Parse

```mermaid
flowchart TD
    A[Presigned URL list, 100k rows] --> B[0. Land: copy into our S3 bucket<br/>hash while copying]
    B --> C[1. Index and families<br/>source, role, type, family from the path]
    C --> D[2. Exact duplicates<br/>SHA-256 unique key]
    D --> E[3. Check and fix<br/>real type, unzip, repair, split huge PDFs]
    E --> R{4. Router by real format}
    R -->|XML legislation| P1[CLML XML parser]
    R -->|HTML: EDGAR, UKSC| P2[HTML to markdown]
    R -->|JSON: swarb| P3[Field mapper]
    R -->|PDF| P4[Per-page text-layer test]
    R -->|metadata files| P5[Companion reader<br/>manifest, case page, mods.xml]
    P4 -->|good text| P4a[Local extraction, PyMuPDF]
    P4 -->|scan or garbled| P4b[Mistral OCR batch]
    P4b -->|low-confidence tables| P4c[OCRia-1.5]
    P1 & P2 & P3 & P4a & P4b & P4c --> N[5. Normalised document to S3]
    P5 --> M[Family metadata, Postgres]
    N --> G[6. Near-duplicate grouping, after all batches]
```

### Step 0: Land the files in our own bucket

- **What:** a Distributed Map over the URL list copies every file into `s3://conqr-landing/{content_hash}`, computing SHA-256 while streaming.
- **Why:** the presigned URLs expire on 2026-12-16. The pipeline needs a stable copy it controls, and hashing during the copy means exact duplicates are known before any parsing.
- **Scale:** 55 GB, mostly 5,647 govinfo files. Small files are copied in batches; files over 1 GB use multipart copy.

### Step 1: Index and families (no AI)

- **What:** `scripts/derive_index.py` gives every file a source, format, role, path-derived type and family. Already run on all 100k: see `data/corpus_index.csv`.
- **Primary rendition per family:**
  - **Legislation:** the `original` XML first (structured and exact), then `revised` XML, then the print PDF. The manifest is metadata. Memoranda, impact assessments and policy notes are supporting documents.
  - **UKSC:** the judgment HTML if present, otherwise the judgment PDF. The press summary is a supporting document; the case page is metadata.
  - **EDGAR:** each exhibit is its own document, grouped under its filing (accession number).
  - **govinfo ZIP:** the PDF inside is the document; `mods.xml` is metadata.
- **Why:** it avoids parsing and paying for the same text two or three times, and answers can still cite every rendition.

### Step 2: Exact duplicates

- **What:** one insert per file on a unique `content_hash`. A file whose hash already exists is linked to the existing document and skipped.
- **Why:** exact, free, and safe when 50 batches run at once.

### Step 3: Check and fix

- **Real type:** read the type from the file's first bytes, never from its extension.
- **ZIP:** unpack the 2,114 govinfo packages; each member becomes a child file linked to its parent.
- **Broken PDFs:** repair with pikepdf. Locked PDFs are marked `needs_password`.
- **Huge PDFs:** 142 files are over 50 MB, mostly Federal Register daily issues up to 1.5 GB. Split them into parts below Mistral's per-call limits (about 50 MB and 1,000 pages). A Federal Register issue bundles hundreds of separate notices, so it is also split into one document per notice at its notice boundaries.
- **Tiny files** are not junk here: swarb summaries are 1 KB by design. Only zero-byte files are skipped.

### Step 4: Router by real format, six parsers

| Format | Files (approx.) | Parser | Why |
| --- | ---: | --- | --- |
| Legislation XML (CLML) | 4,529 content + 13,219 manifests | lxml over the legislation.gov.uk schema | Sections, titles and dates are already tagged; parsing is exact and free |
| HTML / HTM (EDGAR, UKSC) | 20,147 | HTML to markdown (MarkItDown or trafilatura); tables kept | Born-digital text; image-only HTML pages go to OCR |
| JSON (swarb) | 10,313 | Field mapper | Already structured; just map fields |
| PDF | 44,310 content PDFs | Per-page text-layer test, then local extraction or OCR | Most legal PDFs are digital; OCR only where needed |
| ZIP | 2,114 | Unpack, then route each member | Court opinion packages |
| Word (.docx) | 0 in this corpus | MarkItDown plus a tracked-changes pre-pass | Kept for customer uploads |

### Step 5: PDFs, decided page by page

1. Open the PDF with PyMuPDF and measure text characters per page.
2. **Good text layer** (200 or more readable characters): extract locally. Free and exact.
3. **No text, or garbled text:** send the page to Mistral OCR in the batch's OCR job.
   - The batch file holds pre-signed S3 links, not the PDFs themselves, because batch files are capped at 512 MB.
   - Results are downloaded as soon as the job finishes, because Mistral keeps them for 24 hours.
4. **OCR pages with low-confidence blocks** (mostly tables) are re-parsed with OCRia-1.5.

**Why page by page:** legal PDFs are often mixed. A digital judgment can end with a scanned signed annex, and a gazette can mix typed pages with scans.

**Languages:** Indian sources may be Hindi or bilingual. Mistral OCR handles Devanagari, and the normalised document records each block's language.

### Step 6: Normalised document (same shape for every parser)

```json
{
  "doc_id": "sha256:…", "family_id": "uksc/uksc-2018-0037", "rendition": "judgment-pdf", "is_primary": true,
  "source": "uksc", "format": "pdf", "parser": "pymupdf", "parser_version": "pymupdf-1.28/text-v1",
  "pages": 42, "languages": ["en"],
  "blocks": [
    {"type": "heading", "text": "JUDGMENT", "page": 1, "confidence": 1.0, "ocr": false},
    {"type": "paragraph", "text": "…", "page": 3, "confidence": 1.0, "ocr": false},
    {"type": "table", "markdown": "| … |", "page": 17, "confidence": 0.71, "ocr": true}
  ],
  "flags": {"has_unaccepted_redlines": false, "had_scanned_pages": true, "split_from": null}
}
```

### Step 7: Near-duplicate grouping (after all batches)

- **What:** MinHash LSH over the normalised text of the whole collection.
- **Expected cases:** the same judgment uploaded under two case numbers, amended instruments, a press summary that repeats a judgment's text.
- **Rule:** group and link versions, never delete. It doesn't block any batch.

---

## Stage 2: Metadata

### Principle: take each field from the cheapest reliable source

```mermaid
flowchart LR
    T1[Tier 1: the path<br/>source, court, year, form, exhibit, legislation type and number] --> F[Field values<br/>+ where each came from]
    T2[Tier 2: companion files<br/>manifest.xml, UKSC case page, ZIP mods.xml, swarb JSON, EDGAR IDs] --> F
    T3[Tier 3: Claude Haiku<br/>only fields still missing, with page + quote] --> F
    F --> V{Checks<br/>quote on page, formats, schema,<br/>Tier 2 vs Tier 3 agreement}
    V -->|pass| S[(Postgres: one row per value + snapshot)]
    V -->|fail| H[Sonnet retry, then a person]
```

| Tier | Source | Example fields | Cost | Trust |
| --- | --- | --- | --- | --- |
| 1 | File path | Court and bench, year, SEC form, exhibit number, legislation type, year and number, CIK, accession number | Free | Exact |
| 2 | Companion metadata | Legislation title, made / laid / in-force dates (manifest); UKSC parties, judges, hearing and judgment dates (case page); court, case number, parties (govinfo `mods.xml`); swarb fields | Free | High |
| 3 | LLM on the text | Everything else: parties to a contract, contract value, outcome of a judgment, statutes cited, notification subject | Cents | Verified by quote checks |

**Why:** the brief asks AI to decide what matters, and it does where it's needed, which is Tier 3. It shouldn't spend tokens re-reading a date the publisher already put in a manifest. Each stored value records which tier it came from.

### The taxonomy: seeded from paths, extended by discovery

- **Seed (free):** about 25 top-level types from the paths: judgment or opinion, case summary, legislation (by kind), legislative supporting document, gazette or Federal Register notice, and each SEC exhibit class.
- **Discovery (Phase A), only inside broad buckets:**
  - EX-10 material contracts (5,465), to find subtypes such as employment, credit, lease, licence and supply agreements
  - EX-99 exhibits (8,608): press releases, presentations, financial statements
  - Indian High Court files (20,000): final judgment, interim order, bail order
  - Gazette of India notifications (4,062), by subject
  - Federal Register notices: rule, proposed rule, notice

  For each bucket: embed a sample, cluster it, have the taxonomy agent name each cluster, have the schema agent propose fields, test them on unseen documents, and have a person approve once.
- **Why:** discovery runs only where the path can't decide, which cuts the work and keeps types consistent with how the publishers organise their own documents.

### Field dictionary and family schemas

Shared fields (same name and normaliser everywhere): `title`, `doc_type`, `jurisdiction`, `court_or_issuer`, `parties[]` (name, role, canonical entity), `date_*` (ISO), `amount` (value + currency), `citations[]`, `governing_law`, `summary`.

| Family | Type-specific fields |
| --- | --- |
| Judgment / opinion | case number, bench / judges, petitioner(s), respondent(s), counsel, decision date, outcome (allowed, dismissed, remanded…), statutes cited, cases cited, relief granted |
| Legislation | number, enacting body, made / laid / in-force dates, enabling powers, amends / revokes, territorial extent |
| Contract (EX-10, EX-1, EX-2) | agreement type, parties and roles, effective date, term and renewal, governing law, contract value, termination rights, change of control, signatories |
| Corporate exhibit (EX-99, EX-3, EX-4, EX-5…) | company, CIK, filing form, event or purpose, dates, amounts |
| Gazette / Federal Register notice | issuing ministry or agency, notification or docket number, date, subject, affected regulations (CFR parts), effective date |
| Case summary (swarb, press summary) | court, date, citation, holding, linked judgment family |

### The bulk run, inside each batch of 200

1. **Tier 1 and Tier 2 fill-in** (code, no AI).
2. **Classify only where needed:** documents in the broad buckets go into one Haiku batch with that bucket's subtypes. Others keep their path type. A cheap vector match to cluster centres skips the LLM when one subtype clearly wins.
3. **Extract:** one Haiku batch. Each request carries its own type's field list as its output schema and asks only for fields still missing. Requests are sorted by type so the shared instructions and schema are cached. Long documents (Federal Register notices, CFR volumes, long judgments) are extracted section by section below about 80,000 tokens, which keeps every call under Haiku 5.5's 100,000-token price jump.
4. **Check:** the quote must fuzzy-match its page, formats must be valid, and the output must match the schema. Where Tier 2 and the LLM both give a value, they must agree. Failures go to a Sonnet retry, then a person.
5. **Store:** one row per value (value, normalised value, tier, page, quote, confidence, run ID), plus a JSON snapshot per document for fast filters. Mark the document `metadata_done`.

### Evaluation without hand-labelling

1. **Classifier:** hide the path from the model, classify a stratified sample, and compare against the path type. This gives accuracy per type on thousands of documents for free.
2. **Extractor:** run the LLM on documents whose companion metadata already holds the answer, and score the LLM's fields against it:
   - legislation title and dates against the manifest
   - UKSC parties, judges and dates against the case page
   - court opinions' parties and case numbers against `mods.xml`
3. **Fields with no free answer key** (contract value, judgment outcome): 30–50 person-checked documents.

### Cost estimate (to be firmed up after the sample run)

- **LLM:** about 81,000 content documents. With extraction capped at about 5,000 input and 500 output tokens per document, that is roughly 400M input and 40M output tokens. At Haiku 5.5 batch rates ($0.05 and $0.25 per million tokens below 100k-token prompts) that comes to about **$30**, plus a few dollars for Sonnet retries and discovery.
- **OCR:** only pages with no usable text layer. `analysis/sample_summary.md` gives the estimated page count and cost at $2 per 1,000 pages. OCR on every PDF page would be the upper bound.
- **Storage and compute:** small next to model costs. 55 GB of raw files, plus parsed text and metadata.

## Data model (Postgres)

- `families` (family_id, source, primary_doc_id)
- `documents` (doc_id = content hash, family_id, key, format, role, rendition, is_primary, parse_run_id, status)
- `pipeline_state` (doc_id, step, status, attempts, last_error)
- `doc_types` (id, family, name, definition, cues, source = path | discovery, version)
- `field_dictionary` (field_key, data_type, normaliser)
- `schemas` (doc_type_id, version, fields)
- `field_values` (doc_id, field_key, value, value_norm, tier, page, quote, verified, confidence, extraction_run_id)
- `document_snapshot` (doc_id, doc_type, JSONB of current values)
- `entities` / `doc_parties` (canonical party names and aliases)

## Prototype plan

1. **Run the sample profile** (`scripts/profile_sample.py`, about 1,500 files, about an hour). This fills in scans, pages and OCR cost.
2. **Stage 1 prototype on the sample:** the six parsers plus the per-page PDF test, writing normalised JSON.
3. **Stage 2 prototype on about 300 documents** of three types:
   - Indian High Court judgment
   - EX-10 material contract
   - UK statutory instrument

   Tier 1 and 2 fill-in, Haiku extraction with quotes, and the free evaluation against manifests and path labels.

## Questions for Conqr

- Is this corpus representative of what customers upload, or a public benchmark? Customer data is more likely to include Word files and scans.
- Which questions do users ask most? That sets which fields matter in Stage 2.
- Do answers need to cover Hindi text, or English only?
