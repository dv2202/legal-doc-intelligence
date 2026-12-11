# Schema decisions: family templates and per-kind changes

People wrote one template per family (`conqr/data/family_templates.yaml`). For every kind with at least 20 dev files, the type agent read samples of that kind and proposed only differences: add a field the kind needs (with a proof quote) or drop a template field the kind never states. Code then extracted the fields from up to 20 unseen dev files twice, independently, and kept a change only if the numbers met the rules:

- **add:** proof quote found in the cited file, fill ≥ 50%, quote and format checks pass on ≥ 90% of values, and the two runs agree on ≥ 80% of files;
- **drop:** the field is not required in the template and is filled on < 20% of test files.

Agreement shows the extraction is consistent, not that it is correct; correctness is measured separately (silver labels for IDs and dates, a human spot-check for text fields). Dev split only.

## Totals

- Kinds run by the agent: 19; kinds inheriting the template: 43
- Proposals: 34 (27 accepted, 7 rejected)
- Cost: $13.34; agent time (sum over kinds): 239.7 min; tests: 41 by the agent, 0 re-tests by code

## judgment

Judgments, orders and opinions of courts.

Template fields (plus core: title, document_date, jurisdiction, issuing_body, language): `court` (required), `case_number`, `parties` (required), `judges`, `decision_date` (required) [only 5 kind(s)], `order_date` (required) [only 1 kind(s)], `outcome`, `acts_cited`

From the publisher, not the text: `cnr_number` (eCourts case record: Printed in only 14 of 251 test judgments; eCourts holds it for every order.)

### Indian High Court judgment / order (631 dev files)

| Proposal | Change | Proof quote | Fill | Quote ok | Agreement | Decision | Reason |
|---|---|---|---|---|---|---|---|
| `title` | drop | - | 0% | - | - | **rejected** | Indian High Court judgments and orders do not have an official printed document…; required in the template (only a person can drop it) |

Template fields on the same 20 test files (fill/quote ok/agreement): `title` 0%/-/-, `document_date` 100%/100%/95%, `jurisdiction` 90%/100%/80%, `issuing_body` 65%/100%/92%, `language` 100%/100%/95%, `court` 65%/100%/92%, `case_number` 100%/100%/95%, `parties` 90%/100%/78%, `judges` 100%/100%/90%, `order_date` 100%/100%/95%, `outcome` 100%/100%/65%, `acts_cited` 50%/100%/50%

Agent's notes: Dropped 'title' because Indian High Court judgments and orders do not feature a document title/caption (fill was 0.05 in the baseline test and 0.0 when dropped). No additional fields are required: 'cnr_number' is already provided by the publisher via eCourts case records (and printed in only ~5% of judgments), neutral citations appear in only a tiny fraction of recent cases, and all standard case…

Final schema: judgment-v2 + type v2; cost $0.50, 16.1 min, 2 agent tests.

### US federal court opinion package (329 dev files)

| Proposal | Change | Proof quote | Fill | Quote ok | Agreement | Decision | Reason |
|---|---|---|---|---|---|---|---|
| `docket_number` | add | 3:26-cr-00844-LR | 70% | 100% | 86% | **accepted** | US federal district court cases are uniquely identified and tracked by their st…; meets all thresholds |

Template fields on the same 20 test files (fill/quote ok/agreement): `title` 95%/100%/84%, `document_date` 95%/100%/89%, `jurisdiction` 100%/100%/90%, `issuing_body` 100%/100%/85%, `language` 100%/100%/90%, `court` 100%/100%/85%, `case_number` 100%/100%/80%, `parties` 100%/100%/75%, `judges` 85%/100%/82%, `decision_date` 70%/100%/80%, `outcome` 90%/100%/26%, `acts_cited` 85%/100%/47%

Agent's notes: Added docket_number from the canonical field dictionary to capture the standardized US federal district court docket number ('N:YY-tt-NNNNN'). All judgment family template fields have high fill rates (>= 0.60) in US federal court opinion packages, so none are dropped.

Final schema: judgment-v2 + type v2; cost $0.96, 13.2 min, 2 agent tests.

### US Supreme Court slip opinion (81 dev files)

The agent proposed no changes: the template fits this kind.

Template fields on the same 20 test files (fill/quote ok/agreement): `title` 95%/100%/89%, `document_date` 90%/100%/100%, `jurisdiction` 90%/100%/95%, `issuing_body` 95%/100%/37%, `language` 95%/100%/95%, `court` 95%/100%/58%, `case_number` 90%/100%/83%, `parties` 90%/100%/83%, `judges` 90%/100%/100%, `decision_date` 90%/100%/100%, `outcome` 85%/100%/94%, `acts_cited` 80%/100%/35%

Agent's notes: The judgment family template already fits US Supreme Court slip opinions without modification: 1. No drops: All 12 template fields (title, document_date, jurisdiction, issuing_body, language, court, case_number, parties, judges, decision_date, outcome, acts_cited) are consistently present in US Supreme Court slip opinions, achieving fill rates of 70%–95% in testing. None are below the 0.2 fill th…

Final schema: judgment-v2 + type v2; cost $1.25, 23.8 min, 3 agent tests.

### UK Supreme Court judgment (45 dev files)

| Proposal | Change | Proof quote | Fill | Quote ok | Agreement | Decision | Reason |
|---|---|---|---|---|---|---|---|
| `neutral_citation` | add | [2024] UKSC 23 | 100% | 100% | 100% | **accepted** | UK Supreme Court judgments are officially identified and cited by neutral citat…; meets all thresholds |
| `outcome` | drop | - | 5% | 100% | 100% | **accepted** | UK Supreme Court judgments are full-text judicial opinions without a standardiz…; filled on only 0.05 of test files |

Template fields on the same 20 test files (fill/quote ok/agreement): `title` 100%/100%/100%, `document_date` 100%/100%/100%, `jurisdiction` 50%/100%/67%, `issuing_body` 55%/100%/46%, `language` 100%/100%/100%, `court` 50%/100%/55%, `case_number` 85%/100%/100%, `parties` 100%/100%/100%, `judges` 100%/100%/100%, `decision_date` 100%/100%/100%, `outcome` 5%/100%/100%, `acts_cited` 90%/100%/39%

Agent's notes: Added neutral_citation, which is present in 100% of UK Supreme Court judgments and is the standard legal citation format. Dropped outcome, which is absent in 95% of judgments (fill 0.05) due to the lack of a standardized disposition header in UKSC opinions. Kept case_number which reliably captures the court case identifier (e.g. UKSC/2022/0124).

Final schema: judgment-v2 + type v2; cost $1.64, 26.6 min, 3 agent tests.

Kinds that inherit the template unchanged: US Supreme Court bound volume (too few dev files (17)); UKSC written case / statement of facts (too few dev files (2))

## case_summary

Third-party summaries of reported cases (e.g. swarb).

Template fields (plus core: title, document_date, jurisdiction, issuing_body, language): `parties` (required), `court` (required), `decision_date` (required), `judges`, `citations`, `subject_areas`

### UK case law summary (swarb) (269 dev files)

| Proposal | Change | Proof quote | Fill | Quote ok | Agreement | Decision | Reason |
|---|---|---|---|---|---|---|---|
| `neutral_citation` | add | [2004] EWHC 338 (Admin) | 85% | 100% | 100% | **accepted** | Neutral citations uniquely identify UK judicial decisions and serve as a standa…; meets all thresholds |
| `issuing_body` | drop | - | 0% | - | - | **accepted** | UK case law summaries on swarb report court decisions and do not identify an is…; filled on only 0.0 of test files |

Template fields on the same 20 test files (fill/quote ok/agreement): `title` 100%/100%/100%, `document_date` 100%/100%/100%, `jurisdiction` 90%/100%/94%, `issuing_body` 0%/-/-, `language` 95%/100%/95%, `parties` 80%/100%/81%, `court` 80%/100%/88%, `decision_date` 90%/100%/94%, `judges` 20%/100%/100%, `citations` 90%/100%/85%, `subject_areas` 70%/100%/100%

Agent's notes: Dropped issuing_body due to near-zero presence in case law summaries where the deciding body is already captured by court. Added neutral_citation from the field dictionary, which achieved 85% fill rate, 1.0 quote accuracy, and 1.0 agreement.

Final schema: case_summary-v1 + type v2; cost $0.31, 2.6 min, 2 agent tests.

## statute

Acts, statutory instruments, rules, regulations, ordinances and codes.

Template fields (plus core: title, document_date, jurisdiction, issuing_body, language): `year` (required), `number` (required), `long_title`, `enactment_date`, `commencement_date`, `parent_act`, `legislation_type` (required) [only 9 kind(s)]

### EU Regulation (97 dev files)

The agent proposed no changes: the template fits this kind.

Template fields on the same 20 test files (fill/quote ok/agreement): `title` 100%/100%/95%, `document_date` 100%/100%/100%, `jurisdiction` 95%/100%/95%, `issuing_body` 100%/100%/70%, `language` 100%/100%/100%, `year` 100%/100%/100%, `number` 100%/100%/100%, `long_title` 100%/100%/100%, `enactment_date` 100%/100%/100%, `commencement_date` 65%/100%/100%, `parent_act` 90%/100%/67%, `legislation_type` 100%/100%/100%

Agent's notes: The statute family template fits EU Regulation documents well without modifications. All template fields have high fill rates on unseen test documents (document_date 1.0, enactment_date 1.0, issuing_body 1.0, jurisdiction 0.95, language 1.0, legislation_type 1.0, long_title 1.0, number 1.0, year 1.0, parent_act 0.90, commencement_date 0.65), quote_ok is 1.0 across all fields, and no dropped field…

Final schema: statute-v2 + type v1; cost $0.30, 2.0 min, 1 agent tests.

### UK Statutory Instrument (81 dev files)

| Proposal | Change | Proof quote | Fill | Quote ok | Agreement | Decision | Reason |
|---|---|---|---|---|---|---|---|
| `subject` | add | ROAD TRAFFIC | 95% | 100% | 100% | **accepted** | Users filter statutory instruments by subject area or legal category.; meets all thresholds |
| `long_title` | drop | - | 15% | 100% | 33% | **accepted** | Statutory Instruments are secondary legislation and do not have a long title; t…; filled on only 0.15 of test files |

Template fields on the same 20 test files (fill/quote ok/agreement): `title` 100%/100%/100%, `document_date` 95%/100%/100%, `jurisdiction` 45%/100%/54%, `issuing_body` 100%/100%/80%, `language` 100%/100%/100%, `year` 100%/100%/100%, `number` 100%/100%/100%, `long_title` 15%/100%/33%, `enactment_date` 90%/100%/100%, `commencement_date` 100%/100%/100%, `parent_act` 100%/100%/95%, `legislation_type` 80%/100%/79%

Agent's notes: Dropped long_title which is characteristic of primary legislation (Acts) and not secondary legislation like Statutory Instruments (fill < 0.2). Added subject for the SI subject heading / category printed above the title (fill 0.95, agreement 1.0, quote_ok 1.0).

Final schema: statute-v2 + type v1; cost $0.47, 2.8 min, 2 agent tests.

### EU Decision (51 dev files)

The agent proposed no changes: the template fits this kind.

Template fields on the same 20 test files (fill/quote ok/agreement): `title` 100%/100%/80%, `document_date` 100%/100%/95%, `jurisdiction` 100%/100%/95%, `issuing_body` 100%/100%/40%, `language` 100%/100%/95%, `year` 100%/100%/95%, `number` 100%/100%/95%, `long_title` 95%/100%/70%, `enactment_date` 100%/100%/95%, `commencement_date` 40%/100%/100%, `parent_act` 60%/100%/54%, `legislation_type` 100%/100%/95%

Agent's notes: The statute family template already perfectly fits the 'EU Decision' document kind. Testing against 20 unseen documents shows that all existing template fields have high fill rates (commencement_date at 0.40, parent_act at 0.60, and all other fields at 0.95 to 1.00 with quote_ok = 1.00). None of the fields meet the criteria for dropping (fill < 0.20). Furthermore, the template already captures al…

Final schema: statute-v2 + type v1; cost $0.34, 10.8 min, 1 agent tests.

### India Code act (40 dev files)

| Proposal | Change | Proof quote | Fill | Quote ok | Agreement | Decision | Reason |
|---|---|---|---|---|---|---|---|
| `commencement_date` | drop | - | 5% | 100% | 0% | **accepted** | Indian Acts typically specify commencement conditionally (e.g. 'at once', 'with…; filled on only 0.05 of test files |
| `parent_act` | drop | - | 0% | - | - | **accepted** | By definition, parent_act applies to subordinate legislation made under an Act.…; filled on only 0.0 of test files |

Template fields on the same 20 test files (fill/quote ok/agreement): `title` 95%/100%/89%, `document_date` 80%/100%/94%, `jurisdiction` 90%/100%/100%, `issuing_body` 80%/100%/81%, `language` 95%/100%/95%, `year` 90%/100%/95%, `number` 85%/100%/89%, `long_title` 90%/100%/89%, `enactment_date` 80%/100%/94%, `commencement_date` 5%/100%/0%, `parent_act` 0%/-/-

Agent's notes: Dropped commencement_date and parent_act due to fill rates of 0.05 and 0.00-0.05 respectively. The remaining family template fields (title, year, number, document_date, enactment_date, jurisdiction, issuing_body, language, and long_title) perform excellently on India Code acts, all exhibiting fill rates of 0.80–0.95 and strong inter-run agreement.

Final schema: statute-v2 + type v1; cost $1.15, 15.6 min, 2 agent tests.

### US Code of Federal Regulations volume (21 dev files)

| Proposal | Change | Proof quote | Fill | Quote ok | Agreement | Decision | Reason |
|---|---|---|---|---|---|---|---|
| `cfr_parts` | add | Part 60 (§ 60.1 to End) | 95% | 100% | 100% | **accepted** | Specifies the range of parts or chapters included in this volume, identifying i…; meets all thresholds |
| `commencement_date` | drop | - | 0% | - | - | **accepted** | CFR volumes are annual codifications of regulations, not newly enacted statutes…; filled on only 0.0 of test files |
| `enactment_date` | drop | - | 0% | - | - | **accepted** | CFR volumes are compilations of administrative regulations, not enacted statute…; filled on only 0.0 of test files |
| `number` | drop | - | 0% | - | - | **rejected** | CFR volumes do not have a legislation number within a year or series.; required in the template (only a person can drop it) |
| `year` | drop | - | 0% | - | - | **rejected** | CFR volumes do not have a legislation number year; their annual revision date i…; required in the template (only a person can drop it) |

Template fields on the same 20 test files (fill/quote ok/agreement): `title` 100%/100%/55%, `document_date` 100%/100%/100%, `jurisdiction` 90%/100%/100%, `issuing_body` 100%/100%/95%, `language` 100%/100%/100%, `year` 0%/-/-, `number` 0%/-/-, `long_title` 75%/100%/53%, `enactment_date` 0%/-/-, `commencement_date` 0%/-/-, `parent_act` 10%/100%/40%

Agent's notes: Adapted statute template to US Code of Federal Regulations (CFR) volumes: dropped legislation-specific fields (year, number, enactment_date, commencement_date) which never appear (0% fill), and added cfr_parts to capture the specific regulatory parts or chapters contained in each volume (95% fill, 100% agreement, 100% quote rate).

Final schema: statute-v2 + type v1; cost $0.93, 6.4 min, 3 agent tests.

### Northern Ireland Statutory Rule (20 dev files)

| Proposal | Change | Proof quote | Fill | Quote ok | Agreement | Decision | Reason |
|---|---|---|---|---|---|---|---|
| `subject` | add | ROAD TRAFFIC AND VEHICLES | 90% | 100% | 95% | **accepted** | Northern Ireland Statutory Rules are categorized and published under subject he…; meets all thresholds |

Template fields on the same 20 test files (fill/quote ok/agreement): `title` 90%/100%/89%, `document_date` 75%/100%/94%, `jurisdiction` 70%/100%/71%, `issuing_body` 85%/100%/94%, `language` 90%/100%/95%, `year` 90%/100%/95%, `number` 90%/100%/95%, `long_title` 15%/100%/50%, `enactment_date` 75%/100%/94%, `commencement_date` 80%/100%/94%, `parent_act` 85%/100%/83%, `legislation_type` 55%/100%/71%

Agent's notes: Northern Ireland Statutory Rules (NISRs) share the standard UK secondary legislation structure with title, year, number, dates, issuing body, and parent act, all of which fit the statute template well. They consistently carry a subject heading printed above the title (e.g., 'ROAD TRAFFIC AND VEHICLES', 'Pensions', 'POLICE') which achieves 90-100% fill, 100% quote accuracy, and 95% inter-run agree…

Final schema: statute-v2 + type v1; cost $0.72, 31.2 min, 3 agent tests.

Kinds that inherit the template unchanged: India Code rule (too few dev files (19)); Scottish Statutory Instrument (too few dev files (16)); US Public Law (too few dev files (14)); UK Public General Act (too few dev files (13)); India Code repealed act (too few dev files (11)); India Code regulation (too few dev files (8)); UK Local Act (too few dev files (8)); India Code act amendment (too few dev files (7)); India Code statute (too few dev files (7)); Act of the NI Assembly (too few dev files (7)); EU Directive (too few dev files (7)); NI Statutory Rule and Order (too few dev files (7)); legislation (aep) (too few dev files (7)); legislation (asc) (too few dev files (7)); legislation (uksro) (too few dev files (7)); India Code regulation art240 (too few dev files (6)); Act of the Scottish Parliament (too few dev files (6)); legislation (anaw) (too few dev files (6)); legislation (apni) (too few dev files (6)); legislation (nisi) (too few dev files (6)); India Code central ordinance (too few dev files (5)); Welsh Statutory Instrument (too few dev files (5)); legislation (aosp) (too few dev files (5)); US Code title (too few dev files (4)); legislation (ukcm) (too few dev files (4)); legislation (ukmo) (too few dev files (4)); India Code constitution (too few dev files (3)); India Code ordinance (too few dev files (3)); legislation (mwa) (too few dev files (1)); legislation (ukci) (too few dev files (1))

## notice

Gazette notifications, circulars, orders and register issues.

Template fields (plus core: title, document_date, jurisdiction, issuing_body, language): `notification_number`, `ministry`, `subject` (required), `enabling_act`, `effective_date`, `signatory_name`

### Gazette of India notification (265 dev files)

| Proposal | Change | Proof quote | Fill | Quote ok | Agreement | Decision | Reason |
|---|---|---|---|---|---|---|---|
| `effective_date` | drop | - | 0% | - | - | **accepted** | Gazette of India notifications routinely come into effect on the date of their …; filled on only 0.0 of test files |

Template fields on the same 20 test files (fill/quote ok/agreement): `title` 70%/100%/62%, `document_date` 85%/100%/83%, `jurisdiction` 85%/100%/89%, `issuing_body` 85%/100%/61%, `language` 85%/100%/78%, `notification_number` 80%/100%/82%, `ministry` 65%/100%/71%, `subject` 20%/100%/25%, `enabling_act` 60%/100%/64%, `effective_date` 0%/-/-, `signatory_name` 85%/100%/83%

Agent's notes: For the 'Gazette of India notification' document kind, the notice family template fits almost completely: notification_number, ministry, enabling_act, signatory_name, document_date, issuing_body, jurisdiction, language, subject, and title are all well-represented and aligned. The only difference is dropping 'effective_date', which is rarely stated explicitly (fill < 0.2 across all test sets) as n…

Final schema: notice-v2 + type v1; cost $0.95, 31.2 min, 3 agent tests.

### India Code notification (51 dev files)

| Proposal | Change | Proof quote | Fill | Quote ok | Agreement | Decision | Reason |
|---|---|---|---|---|---|---|---|
| `subject` | drop | - | 15% | 100% | 67% | **rejected** | Indian statutory notifications published in the Official Gazette do not contain…; required in the template (only a person can drop it) |
| `effective_date` | drop | - | 15% | 100% | 100% | **accepted** | Statutory notifications rarely specify an explicit effective date, instead typi…; filled on only 0.15 of test files |

Template fields on the same 20 test files (fill/quote ok/agreement): `title` 70%/100%/86%, `document_date` 75%/100%/94%, `jurisdiction` 75%/100%/82%, `issuing_body` 85%/100%/78%, `language` 85%/100%/89%, `notification_number` 70%/100%/73%, `ministry` 75%/100%/75%, `subject` 15%/100%/67%, `enabling_act` 55%/100%/83%, `effective_date` 15%/100%/100%, `signatory_name` 75%/100%/81%

Agent's notes: India Code notifications are statutory notifications published in the central and state Gazettes of India. The base notice family template fits well for document_date, jurisdiction, issuing_body, language, notification_number, ministry, enabling_act, signatory_name, and title (all having fill >= 0.55). However, 'subject' and 'effective_date' are rarely stated (fill < 0.20) because gazette notific…

Final schema: notice-v2 + type v1; cost $0.52, 12.9 min, 2 agent tests.

### US Federal Register daily issue (47 dev files)

| Proposal | Change | Proof quote | Fill | Quote ok | Agreement | Decision | Reason |
|---|---|---|---|---|---|---|---|
| `volume` | add | Vol. 83 | 95% | 100% | 85% | **accepted** | Identifies the volume of the Federal Register daily issue, used in all legal ci…; meets all thresholds |
| `issue_number` | add | No. 38 | 95% | 100% | 85% | **accepted** | Identifies the specific daily issue number within the volume.; meets all thresholds |
| `effective_date` | drop | - | 0% | - | - | **accepted** | A daily issue of the Federal Register is published on its document date and doe…; filled on only 0.0 of test files |
| `ministry` | drop | - | 0% | - | - | **accepted** | The US legal system has executive departments and agencies rather than ministri…; filled on only 0.0 of test files |
| `notification_number` | drop | - | 0% | - | - | **accepted** | Federal Register daily issues are identified by volume and issue number rather …; filled on only 0.0 of test files |
| `signatory_name` | drop | - | 0% | - | - | **accepted** | A daily issue of the Federal Register is not signed by an officer; individual n…; filled on only 0.0 of test files |
| `subject` | drop | - | 0% | - | - | **rejected** | A daily issue contains hundreds of disparate rules, proposed rules, and notices…; required in the template (only a person can drop it) |

Template fields on the same 20 test files (fill/quote ok/agreement): `title` 80%/100%/71%, `document_date` 95%/100%/85%, `jurisdiction` 85%/100%/70%, `issuing_body` 90%/100%/63%, `language` 95%/100%/85%, `notification_number` 0%/-/-, `ministry` 0%/-/-, `subject` 0%/-/-, `enabling_act` 90%/100%/79%, `effective_date` 0%/-/-, `signatory_name` 0%/-/-

Agent's notes: Tailored the notice family template for US Federal Register daily issues by adding volume and issue_number (both present on every issue and critical for legal citations) and dropping effective_date, ministry, notification_number, signatory_name, and subject (all 0% fill rate because daily issues are government-wide periodical compilations without single subjects, effective dates, or signatories).

Final schema: notice-v2 + type v1; cost $0.80, 21.8 min, 2 agent tests.

Kinds that inherit the template unchanged: India Code circular (too few dev files (8)); India Code order (too few dev files (6)); US GPO publication (too few dev files (2))

## contract

Agreements and instruments (in this corpus all filed as SEC exhibits).

Template fields (plus core: title, document_date, jurisdiction, issuing_body, language): `parties` (required), `contract_type` (required), `effective_date`, `termination_date`, `governing_law`, `amount`, `exhibit_number`

From the publisher, not the text: `form_type` (EDGAR filing index: The SEC form an exhibit is attached to is in the filing header, rarely in the exhibit text.)

### SEC exhibit 10: material contract (258 dev files)

| Proposal | Change | Proof quote | Fill | Quote ok | Agreement | Decision | Reason |
|---|---|---|---|---|---|---|---|
| `governing_law` | drop | - | 20% | 100% | 75% | **rejected** | Governing law clauses are typically buried deep within miscellaneous boilerplat…; fill 0.2 >= 0.2 |
| `jurisdiction` | drop | - | 20% | 100% | 40% | **rejected** | Contracts are private bilateral or multilateral agreements between parties rath…; fill 0.2 >= 0.2 |
| `termination_date` | drop | - | 15% | 100% | 75% | **accepted** | Material contracts filed as SEC Exhibit 10 generally terminate upon conditional…; filled on only 0.15 of test files |

Template fields on the same 20 test files (fill/quote ok/agreement): `title` 85%/100%/88%, `document_date` 60%/100%/100%, `jurisdiction` 20%/100%/40%, `issuing_body` 25%/100%/83%, `language` 100%/100%/100%, `parties` 80%/100%/75%, `contract_type` 80%/100%/83%, `effective_date` 25%/100%/71%, `termination_date` 15%/100%/75%, `governing_law` 20%/100%/75%, `amount` 20%/100%/33%, `exhibit_number` 70%/100%/100%

Agent's notes: Evaluated baseline extraction across 60 unseen files over three test runs. The family template already provides all key contract identifying fields including exhibit_number, title, contract_type, parties, document_date, effective_date, amount, and language. Form_type is already supplied by the publisher from the EDGAR filing index. The fields governing_law, jurisdiction, and termination_date cons…

Final schema: contract-v2 + type v2; cost $0.76, 6.0 min, 3 agent tests.

### SEC exhibit 4: instrument defining rights (indenture, notes) (33 dev files)

| Proposal | Change | Proof quote | Fill | Quote ok | Agreement | Decision | Reason |
|---|---|---|---|---|---|---|---|
| `company_name` | add | UPHEALTH, INC. | 85% | 100% | 94% | **accepted** | Identifies the issuing company or registrant whose securities or rights are def…; meets all thresholds |
| `amount` | drop | - | 15% | 100% | 25% | **accepted** | Principal monetary amount is rarely stated in SEC Exhibit 4 instruments definin…; filled on only 0.15 of test files |

Template fields on the same 20 test files (fill/quote ok/agreement): `title` 90%/100%/89%, `document_date` 65%/100%/93%, `jurisdiction` 30%/100%/50%, `issuing_body` 35%/100%/100%, `language` 100%/100%/100%, `parties` 75%/100%/100%, `contract_type` 80%/100%/75%, `effective_date` 50%/100%/90%, `termination_date` 15%/100%/75%, `governing_law` 35%/100%/75%, `amount` 15%/100%/25%, `exhibit_number` 85%/100%/100%

Agent's notes: Added company_name from the canonical field dictionary, which identifies the issuing company/registrant and achieved 85% fill, 100% quote accuracy, and 94% agreement across unseen test documents. Dropped amount from the contract family template because SEC Exhibit 4 filings rarely specify a fixed principal monetary amount (only 15% fill rate).

Final schema: contract-v2 + type v2; cost $0.60, 7.0 min, 2 agent tests.

Kinds that inherit the template unchanged: SEC exhibit 1: underwriting agreement (too few dev files (4)); SEC exhibit 2: merger / acquisition agreement (too few dev files (3)); SEC exhibit 9: voting trust agreement (too few dev files (2))

## filing

SEC filing exhibits other than contracts: charters, opinions, consents, releases, policies.

Template fields (plus core: title, document_date, jurisdiction, issuing_body, language): `company_name` (required), `exhibit_number`, `signatory_name`

From the publisher, not the text: `form_type` (EDGAR filing index: Filled in only 8% of test files from text; the filing header always has it.)

### SEC exhibit 99: press release / other exhibit (213 dev files)

| Proposal | Change | Proof quote | Fill | Quote ok | Agreement | Decision | Reason |
|---|---|---|---|---|---|---|---|
| `signatory_name` | drop | - | 10% | 100% | 100% | **accepted** | SEC Exhibit 99 documents are primarily press releases, investor presentations, …; filled on only 0.1 of test files |

Template fields on the same 20 test files (fill/quote ok/agreement): `title` 95%/100%/84%, `document_date` 75%/100%/100%, `jurisdiction` 35%/100%/57%, `issuing_body` 85%/100%/94%, `language` 100%/100%/100%, `company_name` 100%/100%/100%, `exhibit_number` 80%/100%/100%, `signatory_name` 10%/100%/100%

Agent's notes: Dropped signatory_name as SEC Exhibit 99 documents (press releases and other miscellaneous exhibits) rarely feature signature blocks (fill rate 5-10% < 20%). The existing filing template fields (title, document_date, company_name, issuing_body, exhibit_number, language, jurisdiction) comprehensively cover this document kind. No additions are proposed as Exhibit 99 encompasses heterogeneous disclo…

Final schema: filing-v2 + type v1; cost $0.37, 2.2 min, 2 agent tests.

### SEC exhibit 23: consent of expert (44 dev files)

| Proposal | Change | Proof quote | Fill | Quote ok | Agreement | Decision | Reason |
|---|---|---|---|---|---|---|---|
| `signatory_name` | drop | - | 5% | 100% | 100% | **accepted** | Consents of experts (SEC Exhibit 23) are almost exclusively issued and executed…; filled on only 0.05 of test files |
| `jurisdiction` | drop | - | 5% | 100% | 100% | **accepted** | SEC Exhibit 23 expert consent documents do not state a country or governing leg…; filled on only 0.05 of test files |

Template fields on the same 20 test files (fill/quote ok/agreement): `title` 100%/100%/100%, `document_date` 100%/100%/100%, `jurisdiction` 5%/100%/100%, `issuing_body` 95%/100%/100%, `language` 100%/100%/100%, `company_name` 95%/100%/100%, `exhibit_number` 95%/100%/95%, `signatory_name` 5%/100%/100%

Agent's notes: For SEC Exhibit 23 (consent of expert), the family template fields title, document_date, issuing_body, company_name, exhibit_number, and language fit the document kind exceptionally well (fill >= 0.95, agreement >= 0.95, quote_ok = 1.0). In particular, issuing_body accurately captures the expert accounting firm or auditor. However, signatory_name and jurisdiction are rarely or never stated in the…

Final schema: filing-v2 + type v1; cost $0.40, 4.4 min, 2 agent tests.

### SEC exhibit 3: charter / bylaws (22 dev files)

The agent proposed no changes: the template fits this kind.

Template fields on the same 20 test files (fill/quote ok/agreement): `title` 100%/100%/100%, `document_date` 65%/100%/100%, `jurisdiction` 100%/100%/95%, `issuing_body` 70%/100%/88%, `language` 100%/100%/100%, `company_name` 100%/100%/100%, `exhibit_number` 95%/100%/100%, `signatory_name` 50%/100%/100%

Agent's notes: The base filing family template already fits SEC exhibit 3 (charters and bylaws) well. All template fields have high fill rates (signatory_name at 0.50, document_date at 0.65, issuing_body at 0.70, and all others >= 0.95) and high agreement/quote quality, so no fields meet the drop criterion (fill < 0.2). form_type is already provided by the publisher via the EDGAR index. No additional fields are…

Final schema: filing-v2 + type v1; cost $0.37, 3.1 min, 1 agent tests.

Kinds that inherit the template unchanged: SEC exhibit 5: legal opinion (too few dev files (19)); SEC exhibit 8: tax opinion (too few dev files (8)); SEC exhibit 24: power of attorney (too few dev files (7)); SEC exhibit 19: insider trading policy (too few dev files (5)); SEC exhibit 14: code of ethics (too few dev files (4))
