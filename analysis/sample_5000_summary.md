# 5,000-file prototype sample

- Files: 5,007 in 4,527 families, 7.7 GB to download
- Document kinds covered: 71 of 71
- Primary files (parsed as main text): 4,171
- Split: dev 3,467 files, test 1,540 files
- Orgs: org_a 2,926 files, org_b 2,081 files

## Files per source

| Source | Files | Budget |
| --- | --- | --- |
| legislation | 1100 | 1100 |
| ecourts | 900 | 900 |
| edgar | 900 | 900 |
| govinfo | 500 | 500 |
| uksc | 407 | 400 |
| egazette | 400 | 400 |
| swarb | 400 | 400 |
| indiacode | 250 | 250 |
| scotus | 150 | 150 |

## Edge cases and test buckets (families)

| Tag | Families |
| --- | --- |
| bucket:dup-candidate | 50 |
| bucket:edge:huge>50MB | 8 |
| bucket:edge:large>10MB | 20 |
| bucket:edge:tiny<1KB | 69 |
| bucket:edge:zip | 55 |
| bucket:leg:manifest-only | 33 |
| bucket:leg:revised+original | 60 |
| bucket:maybe:hindi-or-scanned | 142 |
| bucket:maybe:multi-case-order | 100 |
| bucket:meta:contract-ex10 | 342 |
| bucket:twin:html+pdf | 56 |
| bucket:twin:xml+pdf | 36 |
| court-floor | 442 |
| edge:huge>50MB | 8 |
| edge:large>10MB | 40 |
| edge:tiny<1KB | 224 |
| edge:zip | 174 |
| leg:has-supporting | 52 |
| leg:manifest-only | 312 |
| leg:revised+original | 60 |
| leg:revised-only | 88 |
| maybe:hindi-or-scanned | 400 |
| maybe:multi-case-order | 208 |
| meta:contract-ex10 | 350 |
| random-fill | 2595 |
| twin:html+pdf | 60 |
| twin:xml+pdf | 40 |
| type-floor | 540 |
| uksc:case-page | 90 |
