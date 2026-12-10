# Corpus analysis: what is actually in the 100,000 files

Source: `data/legal-corpus-100k-presigned-urls.csv` (100,000 rows: source, S3 key, size, presigned URL, expiry 2026-12-16). Every number here comes from the file list itself, without downloading anything; the full per-file index is in `data/corpus_index.csv` (built by `scripts/derive_index.py`, with no URLs in it). What is inside the files (scans vs text, page counts, languages) comes from the sample run: `analysis/sample_summary.md`.

## The headline findings

1. **There are no Word files.** The brief said "PDF and Word". The bucket holds PDF (45,491), XML (20,216), HTM (19,991), JSON (10,313), ZIP (2,114) and HTML (1,875). The design keeps a `.docx` branch for customer uploads, but this corpus needs parsers for XML, HTML, JSON and ZIP, which the earlier design did not have.
2. **This is a public legal corpus, not a pile of contracts.** It covers court judgments, legislation, regulatory filings and gazettes from India, the UK, the EU and the US. Contracts do exist, as SEC "EX-10 material contract" exhibits (5,465 files).
3. **Only about 45% of files are PDFs, and some of the rest are not documents.** 13,219 files are legislation `manifest.xml` metadata files and 1,562 are UKSC case pages. They carry metadata for free and are not documents to index.
4. **The path already tells us the document type for almost every file.** The source, folder and file name give the court, year, legislation type, SEC form and exhibit number. Stage 2 can take these labels for free and use AI only for finer types and for fields the path cannot give. The same labels give a free test set for the classifier, so we can score it without hand-labelling.
5. **Many files belong to the same document.** A UK statute can have an XML original, a revised XML, a print PDF, an explanatory memorandum and a manifest. A UKSC case has a judgment PDF, sometimes an HTML version, a press summary and a case page. That is 94,141 families across 100,000 files. Processing every rendition would double-count and double-pay.
6. **A few files are enormous.** 142 files are over 50 MB (132 of them US Federal Register daily issues from govinfo, up to 1.5 GB each). They exceed Mistral OCR's per-call limits, and each daily issue bundles hundreds of separate notices, the "binder" problem.
7. **Size is skewed.** 55.0 GB in total, but the median file is 51 KB. govinfo is 35.7 GB of it (65%), from only 5,647 files.

## Files per source

| Source | Files | GB | What it is | Formats |
| --- | ---: | ---: | --- | --- |
| legislation | 33,618 | 5.77 | UK and EU legislation (legislation.gov.uk): Acts, statutory instruments, EU regulations, decisions and directives | XML 20,216 (13,219 are manifests), PDF 13,402 |
| ecourts | 20,000 | 1.56 | Indian High Court judgments and orders, 23 courts, 1973–2026 (mostly 2015–2025) | PDF |
| edgar | 20,000 | 2.90 | SEC filing exhibits: 8-K, 10-K, 10-Q, S-1, S-4, 6-K, 20-F… | HTM 19,991, PDF 9 |
| swarb | 10,313 | 0.02 | Short UK case-law summaries (median 1 KB) | JSON |
| govinfo | 5,647 | 35.71 | US federal court opinions (4,310), Federal Register issues (828), CFR volumes (267), Public Laws (199), US Code (41) | PDF 3,533, ZIP 2,114 |
| uksc | 4,080 | 0.83 | UK Supreme Court: judgments, press summaries, written cases, case pages | PDF 2,205, HTML 1,875 |
| egazette | 4,062 | 4.49 | Gazette of India notifications, 2017–2026 (median 1 MB, so possibly scanned) | PDF |
| indiacode | 1,826 | 3.13 | India Code: central and state acts, rules, notifications, repealed acts | PDF |
| scotus | 454 | 0.60 | US Supreme Court slip opinions and bound volumes | PDF |

## What role each file plays

| Role | Files | Meaning | What the pipeline does with it |
| --- | ---: | --- | --- |
| document | 78,786 | The main text of a document | Parse, extract metadata, index |
| metadata-companion | 14,781 | Legislation manifests, UKSC case pages | Read as metadata for the family; do not index as a document |
| alternate-rendition | 3,806 | Same document in another format (revised XML, judgment HTML) | Keep one primary rendition per family; link the rest |
| supporting-document | 2,627 | Explanatory memoranda, impact assessments, press summaries | Index, linked to the main document |

Caveat on families: 11,356 legislation families contain only a manifest (metadata, no text), and 3,115 contain only a revised version. In those, the revised version becomes the primary rendition.

## The document types the paths already give us

Grouping the 331 path-derived types gives about 25 top-level types, which becomes the seed taxonomy for Stage 2:

- **Judgments and opinions:** Indian High Court judgment or order (20,000), US federal court opinion (4,310), UK Supreme Court judgment (1,198), US Supreme Court opinion (454).
- **Case summaries:** swarb UK case summary (10,313), UKSC press summary (1,196).
- **Legislation:** EU regulation (6,885), UK statutory instrument (5,280), EU decision (2,281), NI statutory rule (1,063), UK Act (940), Scottish SI (836), Welsh SI (520), EU directive (489), India Code acts, rules and notifications (1,826), US Public Law (199), US Code (41).
- **Supporting legislative documents:** explanatory memoranda (853), impact assessments (192), policy notes (124).
- **Regulatory publications:** Gazette of India notification (4,062), Federal Register daily issue (828), CFR volume (267).
- **SEC exhibits (by exhibit number):** EX-99 press releases and other (8,608), **EX-10 material contracts (5,465)**, EX-23 consents (1,828), EX-4 instruments such as indentures and notes (1,316), EX-3 charters and bylaws (954), EX-5 legal opinions (701), EX-1 underwriting agreements (385), EX-2 merger agreements (334), EX-8 tax opinions (188), EX-24 powers of attorney (120).

**Where the path is not enough:** these broad types need the AI discovery step to find subtypes:
- EX-10 contracts: employment, credit, lease, licence, supply and so on.
- EX-99: press release, investor presentation, financial statements.
- Indian High Court files: final judgment, interim order, bail order.
- Gazette notifications, by subject.
- Federal Register notices: rule, proposed rule, notice.

## Edge cases the pipeline must handle

- **Tiny files:** 5,459 files under 1 KB. Most are swarb summaries (5,013, normal) and EDGAR EX-23 consents (445, short but real). None are zero bytes.
- **Huge files:** 586 files over 10 MB and 142 over 50 MB. The largest are Federal Register daily issues (1.5 GB) and some India Code and legislation PDFs (up to 205 MB).
- **ZIP packages:** 2,114 govinfo court packages that must be unpacked before parsing.
- **Bilingual and Hindi documents:** likely in egazette, indiacode and ecourts. The sample run measures how many contain Devanagari text.
- **Duplicates:** no duplicate keys. 13,911 files share a size with another file from the same source; these are duplicate candidates only, and the sample run checks them by hash.
- **The URLs expire on 2026-12-16 at 18:49 UTC.** The pipeline must copy files into our own landing bucket, not keep these links.

## What the sample run adds

`scripts/profile_sample.py` downloads a stratified sample of about 1,500 files and measures what the file list cannot show:
- the share of PDFs that are scans, have a good text layer, or are garbled
- page counts and bytes per page, which give an estimate of total pages and OCR cost
- real file type against extension
- encrypted or broken files
- ZIP contents
- image-only HTML
- Hindi text
- exact duplicates

It also saves the first 2,000 characters of each file, ready for the Stage 2 prototype.
