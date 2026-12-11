# Can we trust the extracted metadata?

1,238 documents extracted.

## 1. Silver accuracy by field and value source

Silver labels come from file paths the extractor never saw. 'Accuracy' = share of filled values that match.

| Field | Value source | Values | Accuracy |
| --- | --- | ---: | ---: |
| case_id | model | 25 | 100.0% |
| case_id | not filled / review | 3 | — |
| cnr_number | not filled / review | 248 | — |
| decision_date | model | 126 | 100.0% |
| decision_date | not filled / review | 3 | — |
| docket_number | model | 19 | 68.4% |
| docket_number | not filled / review | 6 | — |
| exhibit_number | model | 204 | 97.5% |
| exhibit_number | not filled / review | 67 | — |
| form_type | model | 29 | 79.3% |
| form_type | not filled / review | 248 | — |
| legislation_type | model | 84 | 98.8% |
| legislation_type | not filled / review | 1 | — |
| legislation_type | publisher | 109 | 100.0% |
| number | model | 91 | 98.9% |
| number | not filled / review | 4 | — |
| number | publisher | 122 | 100.0% |
| order_date | model | 236 | 100.0% |
| order_date | not filled / review | 12 | — |
| year | model | 92 | 100.0% |
| year | not filled / review | 3 | — |
| year | publisher | 122 | 100.0% |

## 2. Does each value follow from its own quote?

Overall: 7,503 of 7,949 model values (94.4%) are found in their quote (dates: day, month and year present; text: fuzzy match ≥ 80).

| Field | Values | Consistent |
| --- | ---: | ---: |
| jurisdiction | 829 | 65.6% |
| legislation_type | 85 | 68.2% |
| year | 122 | 69.7% |
| effective_date | 37 | 81.1% |
| parties | 156 | 91.7% |
| parent_act | 81 | 92.6% |
| contract_type | 113 | 92.9% |
| number | 127 | 93.7% |
| jurisdiction_of_incorporation | 17 | 94.1% |
| commencement_date | 111 | 94.6% |
| enactment_date | 137 | 95.6% |
| document_date | 1094 | 97.5% |
| ministry | 118 | 99.2% |
| enabling_act | 127 | 99.2% |
| gazette_part | 128 | 99.2% |
| signatory_designation | 139 | 99.3% |
| issue_number | 142 | 99.3% |
| company_name | 145 | 99.3% |
| title | 905 | 99.4% |
| exhibit_number | 207 | 99.5% |
| issuing_body | 984 | 99.7% |
| court | 311 | 100.0% |
| order_date | 249 | 100.0% |
| case_number | 369 | 100.0% |
| judges | 22 | 100.0% |
| form_type | 29 | 100.0% |
| expert_name | 20 | 100.0% |
| report_date | 20 | 100.0% |
| sec_file_number | 17 | 100.0% |
| amount | 33 | 100.0% |
| governing_law | 24 | 100.0% |
| termination_date | 11 | 100.0% |
| ticker_symbol | 58 | 100.0% |
| law_firm | 8 | 100.0% |
| file_number | 136 | 100.0% |
| signatory_name | 142 | 100.0% |
| enabling_section | 125 | 100.0% |
| notification_number | 107 | 100.0% |
| volume | 26 | 100.0% |
| long_title | 47 | 100.0% |
| decision_date | 205 | 100.0% |
| docket_number | 19 | 100.0% |
| neutral_citation | 142 | 100.0% |
| case_id | 25 | 100.0% |

Examples flagged (often paraphrased dates or names, worth a look):

- `raw/ecourts/hc/10_8/patnahcucisdb94/2012/BRHC010079992012_1_2012-01-12.pdf` **jurisdiction** = 'India' — quote: “IN THE HIGH COURT OF JUDICATURE AT PATNA”
- `raw/ecourts/hc/10_8/patnahcucisdb94/2012/BRHC010086282012_1_2012-03-14.pdf` **jurisdiction** = 'India' — quote: “6. The State Of Bihar Through The Secretary, Higher Education”
- `raw/ecourts/hc/10_8/patnahcucisdb94/2012/BRHC010176722012_1_2012-08-02.pdf` **jurisdiction** = 'India' — quote: “IN THE HIGH COURT OF JUDICATURE AT PATNA
Criminal Miscellaneous No.23697 of 2012”
- `raw/ecourts/hc/10_8/patnahcucisdb94/2012/BRHC010302962011_1_2012-10-17.pdf` **jurisdiction** = 'India' — quote: “IN THE HIGH COURT OF JUDICATURE AT PATNA
Civil Writ Jurisdiction Case No.5546 of 2011 
====================================================== 
1. Uma Devi, wife”
- `raw/ecourts/hc/10_8/patnahcucisdb94/2012/BRHC010391502012_1_2012-09-25.pdf` **jurisdiction** = 'India' — quote: “IN THE HIGH COURT OF JUDICATURE AT PATNA
Civil Writ Jurisdiction Case No.17946 of 2012
======================================================
Prahalad Choudhary”
- `raw/ecourts/hc/10_8/patnahcucisdb94/2012/BRHC010688222012_1_2012-01-25.pdf` **jurisdiction** = 'India' — quote: “IN THE HIGH COURT OF JUDICATURE AT PATNA
Criminal Miscellaneous No.2074 of 2012 
====================================================== 
Bhim Pandey
.... .... P”
- `raw/ecourts/hc/10_8/patnahcucisdb94/2012/BRHC010941792012_1_2012-12-04.pdf` **jurisdiction** = 'India' — quote: “IN THE HIGH COURT OF JUDICATURE AT PATNA
Criminal Miscellaneous No.46458 of 2012”
- `raw/ecourts/hc/10_8/patnahcucisdb94/2014/BRHC010572802011_1_2014-01-10.pdf` **jurisdiction** = 'India' — quote: “The State Of Bihar & Ors.”
- `raw/ecourts/hc/10_8/patnahcucisdb94/2014/BRHC010799422013_1_2014-04-23.pdf` **jurisdiction** = 'India' — quote: “1. Sri Ashok Kumar Sinha, the State of Bihar, through the Chief Secretary,
Government of Bihar, Patna”
- `raw/ecourts/hc/10_8/patnahcucisdb94/2014/BRHC010799922013_1_2014-04-29.pdf` **jurisdiction** = 'India' — quote: “The State of Bihar through Mr. Amrit Lal Meena, the Secretary 
Department of Rural Development, Govt. Of Bihar, Patna”
- `raw/ecourts/hc/10_8/patnahcucisdb94/2015/BRHC010187232015_1_2015-05-13.pdf` **jurisdiction** = 'India' — quote: “IN THE HIGH COURT OF JUDICATURE AT PATNA”
- `raw/ecourts/hc/10_8/patnahcucisdb94/2015/BRHC010475642015_1_2015-06-02.pdf` **jurisdiction** = 'India' — quote: “lodged for offence under sections
341, 323,307,376D/34 IPC on the allegation of committing”

## 3. Self-agreement (second extraction, stronger setting)

40 random documents re-extracted ($0.82). When both runs gave a value, they agreed on 217 of 222 (97.7%). One run empty, the other not: 43. Both empty: 92.

- `raw/indiacode/punjab/notification/586935/chandola-eng-1.pdf` **jurisdiction**: 'India' vs 'Punjab'
- `raw/legislation/eur/2009/612/original__data.xml` **jurisdiction**: 'European Union' vs 'European Community'
- `raw/ecourts/hc/24_17/gujarathc/1999/GJHC240272661998_1_1999-12-29.pdf` **title**: 'ORAL COMMON JUDGEMENT' vs 'DHARANGADHARA CHEMICAL WORKS LTD, Versus STATE OF GUJARAT'
- `raw/egazette/2023/250243.pdf` **issuing_body**: 'Central Government' vs 'Ministry of Labour and Employment'
- `raw/swarb/commission-v-united-kingdom-c-308-14-ecj-14-jun-2016.json` **neutral_citation**: '[2016] EUECJ C-308/14' vs 'ECLI:EU:C:2016:436'

## 4. Status per field

| Field | ok | absent | review |
| --- | ---: | ---: | ---: |
| title | 905 | 333 | 0 |
| issuing_body | 984 | 254 | 0 |
| jurisdiction | 829 | 409 | 0 |
| document_date | 1094 | 144 | 0 |
| parties | 156 | 453 | 0 |
| case_number | 369 | 128 | 0 |
| court | 311 | 54 | 0 |
| judges | 22 | 343 | 0 |
| year | 246 | 39 | 0 |
| number | 251 | 34 | 0 |
| enactment_date | 252 | 33 | 0 |
| commencement_date | 111 | 174 | 0 |
| exhibit_number | 207 | 69 | 1 |
| order_date | 249 | 12 | 0 |
| decision_date | 205 | 20 | 0 |
| legislation_type | 194 | 1 | 0 |
| notification_number | 107 | 55 | 0 |
| neutral_citation | 142 | 16 | 0 |
| company_name | 145 | 10 | 0 |
| issue_number | 142 | 12 | 0 |
| ministry | 118 | 35 | 0 |
| file_number | 136 | 17 | 0 |
| signatory_name | 142 | 11 | 0 |
| signatory_designation | 139 | 14 | 0 |
| enabling_act | 127 | 23 | 0 |
| enabling_section | 125 | 25 | 0 |
| gazette_part | 128 | 0 | 0 |
| amount | 33 | 89 | 0 |
| contract_type | 113 | 9 | 0 |
| governing_law | 24 | 98 | 0 |
| effective_date | 37 | 85 | 0 |
| termination_date | 11 | 111 | 0 |
| ticker_symbol | 58 | 49 | 0 |
| parent_act | 81 | 6 | 0 |
| long_title | 47 | 14 | 0 |
| form_type | 29 | 1 | 0 |
| sec_file_number | 17 | 12 | 0 |
| case_id | 25 | 3 | 0 |
| volume | 26 | 0 | 0 |
| jurisdiction_of_incorporation | 17 | 8 | 0 |
| docket_number | 19 | 6 | 0 |
| expert_name | 20 | 0 | 0 |
| report_date | 20 | 0 | 0 |
| law_firm | 8 | 1 | 0 |