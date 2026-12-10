# Prototype eval report

Run at 2026-12-10 19:45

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

