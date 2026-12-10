# Prototype eval report

Run at 2026-12-10 20:12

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
| Macro F1 | 0.833 |
| Accuracy | 93.4% |
| Sent to unknown queue | 24 |

**Weakest kinds**

| Kind | F1 |
| --- | --- |
| India Code statute | 0.000 |
| India Code repealed act | 0.000 |
| legislation (apgb) | 0.000 |
| SEC exhibit 1: underwriting agreement | 0.000 |
| legislation (mwa) | 0.333 |
| India Code act amendment | 0.333 |
| SEC exhibit 19: insider trading policy | 0.500 |
| SEC exhibit 2: merger / acquisition agreement | 0.571 |

