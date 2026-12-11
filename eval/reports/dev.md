# Prototype eval report

Run at 2026-12-11 08:06

## Metadata extraction

- Proof quotes found in the text: 100.0% of 11753 values
- Values sent to review: 1

## RAG and answering

| Route | Cases | Right route | Recall@10 | nDCG@10 | Answer right | List recall | List precision | Not-found right | Asked user | Wrong not-found |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| metadata_fact | 60 | 61.7% | 100.0% | 100.0% | 65.0% | — | — | — | — | 30.0% |
| search | 60 | 100.0% | 95.6% | 95.3% | — | — | — | — | — | 1.7% |
| list_all | 30 | 100.0% | 4.2% | 8.1% | — | 4.4% | 19.0% | — | — | 0.0% |
| ask_user | 10 | 90.0% | — | — | — | — | — | — | 90.0% | — |
| not_found | 15 | 100.0% | — | — | — | — | — | 100.0% | — | — |
| isolation | 24 | 83.3% | — | — | — | — | — | 83.3% | — | — |

- **Org leaks (must be 0): 0**
- Citations whose quote is not in the cited file: 0 of 391
- Latency p50 / p95: 1817 / 4233 ms
- Mean cost per question: $0.0046

