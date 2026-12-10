"""Phase 0 check: Postgres tables, OpenSearch health, env, and one fetch per source from S3.

    uv run python scripts/check_setup.py
"""
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import httpx                                           # noqa: E402

from conqr import source                               # noqa: E402
from conqr.config import cfg, data_root, env, path     # noqa: E402
from conqr.db import conn                              # noqa: E402

TABLES = {"files", "file_versions", "idempotency_keys", "run_state", "ingest_queue", "ocr_queue",
          "companion_metadata", "schemas", "metadata_values", "metadata_snapshots", "review_queue",
          "answer_cache", "audit_log", "cost_log"}


def main():
    ok = True
    with conn() as c:
        got = {r["tablename"] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'")}
        n = c.execute("SELECT count(*) AS n FROM files").fetchone()["n"]
    miss = TABLES - got
    print(f"postgres: {len(got & TABLES)}/{len(TABLES)} tables, files={n}" + (f", missing {sorted(miss)}" if miss else ""))
    ok &= not miss

    h = httpx.get(env(cfg()["opensearch"]["url_env"]) + "/_cluster/health", timeout=10).json()
    print(f"opensearch: {h['status']}")
    ok &= h["status"] in ("green", "yellow")

    print(f"data_root: {data_root()} exists={data_root().exists()}")
    ok &= data_root().exists()
    for k in ("GEMINI_API_KEY", "MISTRAL_API_KEY"):
        print(f"{k}: {'set' if env(k, required=False) else 'not set yet'}")

    # Smallest file of each source, fetched over its presigned URL (URL never printed).
    smallest = {}
    with open(path("sample"), newline="") as f:
        for r in csv.DictReader(f):
            s = int(r["size_bytes"])
            if r["source"] not in smallest or s < smallest[r["source"]][1]:
                smallest[r["source"]] = (r["key"], s)
    for src, (key, size) in sorted(smallest.items()):
        try:
            got = source.fetch(key)
            print(f"s3 fetch {src:12s} ok  {size:>8d} B  sha256={got.sha256[:12]}")
        except Exception as e:  # noqa: BLE001
            ok = False
            print(f"s3 fetch {src:12s} FAILED {type(e).__name__}: {e}")
    print("SETUP OK" if ok else "SETUP INCOMPLETE")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
