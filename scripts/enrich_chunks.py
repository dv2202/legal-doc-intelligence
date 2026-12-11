"""Copy each file's main metadata fields onto its chunks in OpenSearch (no re-embedding, no paid calls).

Reads the latest metadata snapshots from Postgres and writes `meta.<field>` on every child and parent
chunk of that file, matching on org_id and doc_id. Only values that passed validation (status ok) are
copied. Safe to re-run.

    uv run python scripts/enrich_chunks.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from conqr import search                    # noqa: E402
from conqr.db import connect                # noqa: E402

SCRIPT = "ctx._source.meta = params.meta"


def main():
    idx, _, pidx = search.names()
    c = search.client()
    for i in (idx, pidx):
        c.indices.put_mapping(index=i, body={"properties": {"meta": {"properties": search.META_PROPS}}})
    with connect() as db:
        rows = db.execute("SELECT org_id, doc_id, snapshot FROM metadata_snapshots").fetchall()
    n_docs = n_chunks = 0
    for r in rows:
        fields = r["snapshot"].get("fields", {})
        meta = {}
        for f in search.META_FIELDS:
            v = fields.get(f) or {}
            if v.get("status") == "ok" and v.get("value") not in (None, "", []):
                val = v["value"]
                meta[f] = "; ".join(map(str, val)) if isinstance(val, list) else str(val)
        if not meta:
            continue
        q = {"bool": {"filter": [{"term": {"org_id": r["org_id"]}}, {"term": {"doc_id": r["doc_id"]}}]}}
        for i in (idx, pidx):
            res = c.update_by_query(index=i, body={"query": q, "script": {"source": SCRIPT, "params": {"meta": meta}}},
                                    conflicts="proceed", refresh=False, request_timeout=300)
            n_chunks += res.get("updated", 0) if i == idx else 0
        n_docs += 1
    c.indices.refresh(index=f"{idx},{pidx}")
    print({"docs": n_docs, "children_updated": n_chunks})


if __name__ == "__main__":
    main()
