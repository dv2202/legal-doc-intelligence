# Conqr take-home: document AI over 100,000 legal files

| Path | What it is |
| --- | --- |
| `CLAUDE.md` | Instructions Claude Code reads automatically |
| `docs/ARCHITECTURE.md` | The architecture in words (diagrams are in the Claude Doc) |
| `docs/BUILD_PLAN.md` | Prototype phases, local stand-ins, pass targets |
| `analysis/corpus_analysis.md` | What the 100,000 files contain |
| `analysis/sample_5000_summary.md` | What the 5,000-file sample covers |
| `data/corpus_index.csv` | URL-free index of all files |
| `data/sample_5000.csv` | The sample: family, primary flag, dev/test split, org, test tags |
| `scripts/select_sample.py` | Picks the sample |
| `scripts/download_sample.py` | Downloads the sample (or all files) to the SSD, resumable, with SHA-256 |
| `eval/` | Test cases, metrics and report for every stage |

## Start
```
export DATA_ROOT=/Volumes/<your SSD>/conqr
python scripts/download_sample.py --workers 16      # about 7.7 GB
python eval/test_harness.py                         # harness self-test
claude                                              # then: "Do Phase 0 from docs/BUILD_PLAN.md"
```

The signed links in `data/legal-corpus-100k-presigned-urls.csv` expire on 16 Dec 18:49 UTC. Keep that file private; it is git-ignored.
