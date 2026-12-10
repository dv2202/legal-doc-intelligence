"""Load the sample into the files table (idempotent). Run after `docker compose up`.

    uv run python scripts/seed_files.py
"""
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from conqr.config import path          # noqa: E402
from conqr.db import conn              # noqa: E402

COLS = ("doc_id", "org_id", "source", "family", "kind", "role", "ext", "size_bytes", "is_primary", "split")


def rows():
    with open(path("sample"), newline="") as f:
        for r in csv.DictReader(f):
            yield (r["key"], r["org"], r["source"], r["family"], r["kind"] or None, r["role"], r["ext"],
                   int(r["size_bytes"]), r["is_primary"] in ("1", "true", "True"), r["split"])


def main():
    with conn() as c:
        c.execute("CREATE TEMP TABLE files_in (LIKE files INCLUDING DEFAULTS) ON COMMIT DROP")
        with c.cursor().copy(f"COPY files_in ({', '.join(COLS)}) FROM STDIN") as cp:
            for r in rows():
                cp.write_row(r)
        c.execute(f"""
            INSERT INTO files ({', '.join(COLS)})
            SELECT {', '.join(COLS)} FROM files_in
            ON CONFLICT (doc_id) DO UPDATE SET
              org_id = EXCLUDED.org_id, family = EXCLUDED.family, kind = EXCLUDED.kind,
              role = EXCLUDED.role, is_primary = EXCLUDED.is_primary, split = EXCLUDED.split""")
        n = c.execute("SELECT count(*) AS n, count(*) FILTER (WHERE is_primary) AS p FROM files").fetchone()
    print(f"files: {n['n']} rows, {n['p']} primaries")


if __name__ == "__main__":
    main()
