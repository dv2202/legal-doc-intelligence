# Prototype eval report

Run at 2026-12-11 08:25

## Parsing

| Measure | Value |
| --- | --- |
| Primary files | 4171 |
| Parsed (pass) | 4133 (99.1%) |
| Temporary errors | 37 |
| Permanent errors | 1 |
| Missing from results | 0 |
| Routed to the right lane | 100.0% |
| Pages sent to OCR | 2650 |

- Primary file chosen correctly: 100.0% of 4171 families

**Pass rate by edge case**

| Edge case | Files | Pass |
| --- | --- | --- |
| edge:huge>50MB | 8 | 100.0% |
| edge:large>10MB | 40 | 97.5% |
| edge:tiny<1KB | 225 | 100.0% |
| edge:zip | 174 | 98.3% |
| leg:has-supporting | 3 | 100.0% |
| leg:revised+original | 60 | 100.0% |
| leg:revised-only | 88 | 100.0% |
| maybe:hindi-or-scanned | 400 | 98.2% |
| maybe:multi-case-order | 208 | 100.0% |
| twin:html+pdf | 60 | 100.0% |
| twin:xml+pdf | 40 | 100.0% |

- Twin check (PDF text vs XML/HTML text): mean CER 0.937 on 103 pairs; 79 pairs above 10%

## Classification (path hidden)

| Measure | Value |
| --- | --- |
| Files scored | 1254 |
| Macro F1 | 0.811 |
| Accuracy | 93.4% |
| Sent to unknown queue | 24 |

**Weakest kinds**

| Kind | F1 |
| --- | --- |
| India Code repealed act | 0.000 |
| SEC exhibit 1: underwriting agreement | 0.000 |
| legislation (apgb) | 0.000 |
| India Code statute | 0.000 |
| India Code regulation | 0.000 |
| legislation (mwa) | 0.333 |
| India Code act amendment | 0.333 |
| SEC exhibit 19: insider trading policy | 0.500 |

## Metadata extraction

**Against path labels (fields the model never saw)**

| Field | Precision | Recall | F1 | Files |
| --- | --- | --- | --- | --- |
| case_id | 0.0% | 0.0% | 0.0% | 28 |
| cnr_number | 0.0% | 0.0% | 0.0% | 251 |
| decision_date | 100.0% | 98.4% | 99.2% | 129 |
| docket_number | 100.0% | 72.0% | 83.7% | 25 |
| exhibit_number | 97.5% | 73.4% | 83.8% | 271 |
| form_type | 0.0% | 0.0% | 0.0% | 277 |
| legislation_type | 100.0% | 97.9% | 99.0% | 195 |
| number | 100.0% | 97.7% | 98.8% | 218 |
| order_date | 100.0% | 93.2% | 96.5% | 251 |
| year | 100.0% | 99.1% | 99.5% | 218 |

- Overall F1 78.1% on 1863 labelled values

- Overall F1 95.6% on the 1304 labelled values whose field is in the file's schema (not in the schema: case_id, cnr_number, form_type, order_date)

- Proof quotes found in the text: 100.0% of 11753 values
- Values sent to review: 1

## RAG and answering

| Route | Cases | Right route | Recall@10 | nDCG@10 | Answer right | List recall | List precision | Not-found right | Asked user | Wrong not-found |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| metadata_fact | 49 | 89.8% | 100.0% | 100.0% | 98.0% | — | — | — | — | 2.0% |
| one_file | 45 | 80.0% | 95.6% | 93.3% | 80.0% | — | — | — | — | 6.7% |
| search | 60 | 100.0% | 90.4% | 90.7% | — | — | — | — | — | 3.3% |
| list_all | 30 | 100.0% | 95.2% | 91.5% | — | 96.8% | 90.8% | — | — | 0.0% |
| ask_user | 10 | 80.0% | — | — | — | — | — | — | 80.0% | — |
| not_found | 15 | 100.0% | — | — | — | — | — | 100.0% | — | — |
| isolation | 29 | 86.2% | — | — | — | — | — | 86.2% | — | — |

- metadata_fact is scored on reachable cases only: 11 set aside because the gold value is not in the file's text or publisher metadata, only in its path (exhibit_number 1, form_type 10). Rule: eval/build_cases.py reach.

- One-file "answer right" is hand-graded (45 answers, eval/reports/rag_route2_handgrade.md); free-text answers fail a substring match.

- **Org leaks (must be 0): 0**
- Citations whose quote is not in the cited file: 0 of 432
- Latency p50 / p95: 1807 / 5151 ms
- Mean cost per question: $0.0057

