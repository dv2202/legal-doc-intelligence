"""Project time, compute, storage and cost for the full 100,000-file corpus from the sample's measurements.

Reads out/perf/timings.jsonl and runs.jsonl (written by every pipeline run), the cost_log and ocr_queue
tables, and data/corpus_index.csv (what the 100,000 files are). Writes out/perf/projection_100k.md.

Method: for each source, fit work_ms = a + b * MB on the sample's files (fixed cost per file plus
cost per megabyte), then apply it to that source's 100,000-file sizes. OCR pages and model costs are
scaled per source the same way (per MB and per file).

    uv run python scripts/project_100k.py [--workers 8 200] [--net-mbps 10 500]
"""
import argparse
import collections
import csv
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from conqr.config import cfg, data_root, path    # noqa: E402
from conqr.db import connect                     # noqa: E402
from conqr.perf import perf_dir                  # noqa: E402

MB = 2**20


def jl(p: Path) -> list[dict]:
    return [json.loads(l) for l in open(p)] if p.exists() else []


def fit(xs: list[float], ys: list[float]) -> tuple[float, float]:
    """Least squares y = a + b x with a, b >= 0 (falls back to the mean for small or flat samples)."""
    if len(xs) < 5 or max(xs) - min(xs) < 1e-6:
        return (statistics.mean(ys) if ys else 0.0), 0.0
    mx, my = statistics.mean(xs), statistics.mean(ys)
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    b = max(0.0, b)
    a = max(0.0, my - b * mx)
    return a, b


def hours(ms: float) -> str:
    h = ms / 3.6e6
    return f"{h:,.1f} h" if h >= 1 else f"{h * 60:,.0f} min"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, nargs="+", default=[8, 64, 200],
                    help="parallel workers to project wall time for (8 = this Mac, 200 = Distributed Map)")
    ap.add_argument("--net-mbps", type=float, nargs="+", default=[None, 500],
                    help="download MB/s to project with; None = the speed measured in the sample run")
    a = ap.parse_args()

    timings = [t for t in jl(perf_dir() / "timings.jsonl") if t.get("stage") == "parse" and not t.get("skipped")]
    runs = [r for r in jl(perf_dir() / "runs.jsonl") if r.get("stage") == "parse"]
    if not timings:
        sys.exit("no parse timings yet: run pipeline/run.py first")
    latest = {}
    for t in timings:                                      # latest timing per file wins
        latest[t["doc_id"]] = t
    timings = list(latest.values())
    measured_mbps = runs[-1]["mb_per_s"] if runs else None

    corpus = list(csv.DictReader(open(path("corpus_index"), newline="")))
    by_src = collections.defaultdict(list)
    for r in corpus:
        by_src[r["source"]].append(int(r["size_bytes"]))

    s_by_src = collections.defaultdict(list)
    for t in timings:
        s_by_src[t["source"]].append(t)

    with connect() as c:
        ocr = {r["src"]: r for r in c.execute(
            "SELECT split_part(doc_id,'/',2) src, count(*) pages FROM ocr_queue GROUP BY 1")}
        cost = c.execute("""SELECT stage, split_part(coalesce(doc_id,''),'/',2) src, sum(cost_usd) usd,
                            count(DISTINCT doc_id) files FROM cost_log GROUP BY 1, 2""").fetchall()
    parsed_bytes = sum(p.stat().st_size for p in (data_root() / "parsed").glob("*.json"))
    sample_bytes = sum(t["bytes"] for t in timings)
    ocr_price = cfg()["ocr"]["usd_per_1000_pages_batch"] / 1000

    rows, tot = [], collections.Counter()
    for src, sizes in sorted(by_src.items()):
        st = s_by_src.get(src, [])
        n100, mb100 = len(sizes), sum(sizes) / MB
        if not st:
            rows.append([src, f"{n100:,}", f"{mb100:,.0f}", "no sample", "", "", "", ""])
            continue
        ca, cb = fit([t["bytes"] / MB for t in st], [t["work_ms"] for t in st])
        work_ms = ca * n100 + cb * mb100
        s_mb = sum(t["bytes"] for t in st) / MB
        s_pages = sum(t["pages"] or 0 for t in st)
        pages100 = s_pages / s_mb * mb100 if s_mb else 0
        ocr_pages100 = (ocr.get(src, {}).get("pages", 0) / s_mb * mb100) if s_mb else 0
        tot.update(files=n100, mb=mb100, work_ms=work_ms, pages=pages100, ocr_pages=ocr_pages100)
        rows.append([src, f"{n100:,}", f"{mb100:,.0f}", f"{ca:,.0f} ms + {cb:,.0f} ms/MB", hours(work_ms),
                     f"{pages100:,.0f}", f"{ocr_pages100:,.0f}", f"${ocr_pages100 * ocr_price:,.2f}"])

    L = ["# Projection for 100,000 files", "",
         f"From {len(timings):,} sample files measured in `out/perf/timings.jsonl` "
         f"({sample_bytes / MB:,.0f} MB). Re-run this script after each phase; it picks up new stages.", "",
         "## Stage 1 (parse) by source", "",
         "| Source | Files | MB | Fitted work per file | Parse CPU time | Pages (est.) | OCR pages (est.) | OCR cost |",
         "| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: |"]
    L += ["| " + " | ".join(r) + " |" for r in rows]
    L += [f"| **Total** | **{tot['files']:,.0f}** | **{tot['mb']:,.0f}** | | **{hours(tot['work_ms'])}** | "
          f"**{tot['pages']:,.0f}** | **{tot['ocr_pages']:,.0f}** | **${tot['ocr_pages'] * ocr_price:,.2f}** |", ""]

    L += ["## Wall-clock time for Stage 1", "",
          "Wall time = the larger of (CPU time / workers) and (bytes / download speed): the run is bound by "
          "whichever is slower.", "",
          "| Workers | Download speed | CPU-bound time | Network-bound time | Expected wall time |",
          "| ---: | --- | ---: | ---: | ---: |"]
    for w in a.workers:
        for mbps in a.net_mbps:
            sp = mbps if mbps not in (None, "None") else measured_mbps
            if not sp:
                continue
            cpu = tot["work_ms"] / w
            net = tot["mb"] / sp * 1000
            label = f"{sp:,.0f} MB/s" + (" (measured here)" if mbps in (None, "None") else "")
            L.append(f"| {w} | {label} | {hours(cpu)} | {hours(net)} | **{hours(max(cpu, net))}** |")
    L += [""]

    L += ["## Storage", "",
          f"- Raw corpus: {tot['mb'] / 1024:,.1f} GB (read in place from S3, not copied)",
          f"- Parsed JSON: {parsed_bytes / MB:,.0f} MB for the sample, about "
          f"{parsed_bytes / max(sample_bytes, 1) * tot['mb'] / 1024:,.1f} GB for 100,000 files", ""]

    if cost:
        L += ["## Model and API cost (from cost_log, scaled per file by source)", "",
              "| Stage | Sample cost | Sample files | Cost per file | 100k estimate |", "| --- | ---: | ---: | ---: | ---: |"]
        by_stage = collections.defaultdict(lambda: [0.0, 0])
        for r in cost:
            by_stage[r["stage"]][0] += float(r["usd"])
            by_stage[r["stage"]][1] += r["files"]
        for stage, (usd, files) in sorted(by_stage.items()):
            per = usd / max(files, 1)
            L.append(f"| {stage} | ${usd:,.2f} | {files:,} | ${per:,.5f} | ${per * tot['files']:,.2f} |")
        L += [""]

    if runs:
        r = runs[-1]
        L += ["## Measured sample run", "",
              f"- Run `{r['run_id']}`: {r['files']:,} files in {r['wall_s'] / 60:,.1f} min on {r['processes']} "
              f"processes, {r['files_per_min']:,.0f} files/min, {r['mb_per_s']:,.1f} MB/s", ""]

    out = perf_dir() / "projection_100k.md"
    out.write_text("\n".join(L))
    print("\n".join(L))
    print(f"\n-> {out}")


if __name__ == "__main__":
    main()
