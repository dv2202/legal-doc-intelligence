# One-file questions: hand grading

The 45 one-file questions in `eval/cases/rag_route2.jsonl` were written from a passage of each test file before the run. Answers are free text, so the automatic check (gold answer as an exact substring) scores them 8.9%; it rejects "the taxpayer was a barrister" against the gold "A barrister.". Each answer was therefore graded by hand against the passage.

**Result: 36 of 45 right (80%).** Every answered question with a cited quote was right, except two partial answers.

| Failure | Count | Cases |
| --- | --- | --- |
| Asked the user to choose although the title named one file | 7 | ACOLT funding agreement; EC 1910/2005; Cruelty Free International (misspelt title); Warrant Escrow Agreement vs Escrow Agreement; EU 1295/2013; Ealing LBC v Audit Commission (fuzzy match pulled in unrelated ECJ cases) |
| Answered from a stored field that does not answer the question | 2 | Limitation (Amendment) Ordinance 1968 (gave the issuing ministry, not the President who promulgated it); Libero Commodities (gave the court, not the citation) |
| Partial | (counted as wrong above) | Criminal Revision 3347/2017 listed both parties without saying which is the respondent |

Main fix (not applied: the test split is not tuned on): the ambiguity gate fires when a fuzzy title match returns several candidates even if one is an exact or near-exact match; it should prefer a clear winner.
