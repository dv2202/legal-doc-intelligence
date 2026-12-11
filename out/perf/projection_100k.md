# Projection for 100,000 files

From 5,007 sample files measured in `out/perf/timings.jsonl` (7,380 MB). Re-run this script after each phase; it picks up new stages.

## Stage 1 (parse) by source

| Source | Files | MB | Fitted work per file | Parse CPU time | Pages (est.) | OCR pages (est.) | OCR cost |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| ecourts | 20,000 | 1,489 | 31 ms + 134 ms/MB | 14 min | 67,143 | 1,319 | $2.64 |
| edgar | 20,000 | 2,763 | 14 ms + 401 ms/MB | 23 min | 23,362 | 100 | $0.20 |
| egazette | 4,062 | 4,281 | 750 ms + 747 ms/MB | 1.7 h | 69,666 | 5,628 | $11.26 |
| govinfo | 5,647 | 34,058 | 1,329 ms + 20 ms/MB | 2.3 h | 280,404 | 3,238 | $6.48 |
| indiacode | 1,826 | 2,981 | 143 ms + 36 ms/MB | 6 min | 37,980 | 9,801 | $19.60 |
| legislation | 33,618 | 5,502 | 3 ms + 357 ms/MB | 34 min | 164,221 | 1,239 | $2.48 |
| scotus | 454 | 573 | 0 ms + 1,838 ms/MB | 18 min | 110,751 | 54 | $0.11 |
| swarb | 10,313 | 16 | 10 ms + 558 ms/MB | 2 min | 9,969 | 0 | $0.00 |
| uksc | 4,080 | 789 | 27 ms + 319 ms/MB | 6 min | 31,276 | 60 | $0.12 |
| **Total** | **100,000** | **52,452** | | **5.7 h** | **794,772** | **21,439** | **$42.88** |

## Wall-clock time for Stage 1

Wall time = the larger of (CPU time / workers) and (bytes / download speed): the run is bound by whichever is slower.

| Workers | Download speed | CPU-bound time | Network-bound time | Expected wall time |
| ---: | --- | ---: | ---: | ---: |
| 8 | 4 MB/s (measured here) | 43 min | 3.5 h | **3.5 h** |
| 8 | 500 MB/s | 43 min | 2 min | **43 min** |
| 64 | 4 MB/s (measured here) | 5 min | 3.5 h | **3.5 h** |
| 64 | 500 MB/s | 5 min | 2 min | **5 min** |
| 200 | 4 MB/s (measured here) | 2 min | 3.5 h | **3.5 h** |
| 200 | 500 MB/s | 2 min | 2 min | **2 min** |

## Storage

- Raw corpus: 51.2 GB (read in place from S3, not copied)
- Parsed JSON: 643 MB for the sample, about 4.5 GB for 100,000 files

## Measured sample run

- Run `parse-1`: 5,007 files in 29.5 min on 8 processes, 170 files/min, 4.2 MB/s
