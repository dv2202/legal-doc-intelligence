"""Review schema versions: list them, then approve or reject drafts and provisional approvals.

    uv run python scripts/approve_schemas.py            # interactive
    uv run python scripts/approve_schemas.py --list
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from conqr import schemas      # noqa: E402
from conqr.db import conn      # noqa: E402


def show(r):
    f = r["fields"] if isinstance(r["fields"], dict) else json.loads(r["fields"])
    t = (f.get("meta") or {}).get("test") or {}
    print(f"\n== {r['schema_id']} v{r['version']}  status={r['status']}  approved_by={r['approved_by']}")
    for x in f["fields"]:
        st = (t.get("per_field") or {}).get(x["name"], {})
        print(f"  - {x['name']:22s} {x.get('type',''):7s} req={x.get('required')} applies={x.get('applies_to', ['*'])} "
              f"fill={st.get('fill_rate')} checks_ok={st.get('passed_checks_rate')}")
    if t:
        print(f"  test: {t.get('files')} files, quote/checks passed {t.get('quote_found_rate')}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    with conn() as c:
        rows = c.execute("SELECT * FROM schemas ORDER BY schema_id, version").fetchall()
    for r in rows:
        show(r)
    if a.list:
        return
    name = input("\nYour name for the approval record: ").strip() or "reviewer"
    for r in rows:
        if r["status"] == "draft" or (r["approved_by"] or "").startswith("provisional"):
            show(r)
            ans = input("approve (a) / reject (r) / skip (enter)? ").strip().lower()
            if ans == "a":
                schemas.publish(r["schema_id"], r["version"], name)
            elif ans == "r":
                with conn() as c:
                    c.execute("UPDATE schemas SET status='retired', approved_by=%s WHERE schema_id=%s AND version=%s",
                              (f"rejected by {name}", r["schema_id"], r["version"]))


if __name__ == "__main__":
    main()
