"""Count pages waiting for OCR and estimate the Mistral batch cost (no API call).

    uv run python scripts/ocr_estimate.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from conqr.config import cfg      # noqa: E402
from conqr.db import connect      # noqa: E402


def main():
    price = cfg()["ocr"]["usd_per_1000_pages_batch"] / 1000
    with connect() as c:
        tot = c.execute("""SELECT count(*) pages, count(DISTINCT doc_id) docs FROM ocr_queue
                           WHERE status='pending'""").fetchone()
        by_src = c.execute("""SELECT split_part(doc_id, '/', 2) source, count(*) pages, count(DISTINCT doc_id) docs
                              FROM ocr_queue WHERE status='pending' GROUP BY 1 ORDER BY 2 DESC""").fetchall()
        by_reason = c.execute("""SELECT reason, count(*) pages FROM ocr_queue WHERE status='pending'
                                 GROUP BY 1 ORDER BY 2 DESC""").fetchall()
        whole = c.execute("SELECT count(*) n FROM files WHERE status='needs_ocr'").fetchone()["n"]
        part = c.execute("SELECT count(*) n FROM files WHERE status='partial'").fetchone()["n"]
        allpages = c.execute("SELECT sum(n_pages) n FROM parse_results WHERE lane IN ('pdf','zip')").fetchone()["n"] or 0
    print(f"pages waiting for OCR: {tot['pages']:,} in {tot['docs']:,} files "
          f"({whole} need OCR on every page, {part} on some pages)")
    print(f"share of all PDF pages: {tot['pages'] / max(1, allpages):.1%} of {allpages:,}")
    print(f"estimated Mistral batch cost: ${tot['pages'] * price:,.2f} at ${price * 1000:.2f} per 1,000 pages")
    print("\nby source:")
    for r in by_src:
        print(f"  {r['source']:12s} {r['pages']:>7,} pages  {r['docs']:>5,} files  ${r['pages'] * price:,.2f}")
    print("\nby reason:")
    for r in by_reason:
        print(f"  {r['reason']:12s} {r['pages']:>7,}")


if __name__ == "__main__":
    main()
