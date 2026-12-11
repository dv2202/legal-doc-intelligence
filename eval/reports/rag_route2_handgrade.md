# One-file questions: hand grading

The 45 one-file questions in `eval/cases/rag_route2.jsonl` were written from a passage of each test file before any run. Answers are free text, so the automatic check (gold answer as an exact substring) rejects right answers such as "the taxpayer was a barrister" against the gold "A barrister.". Each answer was therefore graded by hand against the passage; grades are in `eval/cases/rag_route2_grades.jsonl`.

**Result (second test run, current pipeline): 36 of 45 right (80%).** The first run also scored 36 of 45, with different misses.

| Failure | Count | Cases |
| --- | --- | --- |
| "Not found": the router guessed a wrong document kind, and the kind filter removed the named file | 2 | Writ Petition (S) No.5054 of 2016 (kind guessed "India Code order"); Trade Union (Wales) Act 2017 (kind guessed "legislation (aosp)") |
| "Not found": the act name was not used to find the file, and the year filter was too wide | 1 | Rajasthan Homoeopathic Medicine Act, 1969 |
| Asked the user to choose between files with similar titles | 3 | Adamescu v Bucharest Appeal Court (vs Pop v Romania); EC 763/97; EU 1295/2013 |
| Answered from a stored field that does not answer the question | 2 | Limitation (Amendment) Ordinance 1968 (gave the issuing ministry, not the President); Libero Commodities (gave the court, not the citation) |
| Partial | 1 | Criminal Revision 3347/2017 listed both parties without saying which is the respondent |

Fixed in the first run's failures: ACOLT funding agreement, EC 1910/2005, Cruelty Free International, Warrant Escrow Agreement and Ealing LBC are now answered correctly.

After this run, a kind guess no longer filters a file the question names by number or title (the first row above). That change was made after the test run and is not scored here.
