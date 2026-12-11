"""Few-shot examples for extraction: approved dev documents, shown before the document to extract.

Bank (out/fewshot_bank.jsonl), built from DEV-split extractions only. A dev document is approved when
  - every filled field has status ok (quote found, format and cross-field checks passed), and
  - every label its path gives away (eval/labels.py, the same rules as the silver labels) matches the
    extracted value. Paths are used only here, on dev, to vet examples; the extractor never sees them.
Test-split answers are never read.

Selection for one document: `fixed_per_kind` fixed examples of its kind (same for every file of the kind,
so they sit in the shared prompt prefix and benefit from implicit caching) plus `nearest` examples chosen
by embedding cosine, same kind and same org only (org isolation), never the document itself.

    uv run python -m conqr.fewshot build                 # from the dev extractions in Postgres
    uv run python -m conqr.fewshot build <metadata.jsonl>  # from an experiment run's output
"""
import json
import os
import random
import sys
import threading
from pathlib import Path

import numpy as np

from . import docs, llm
from .config import ROOT, cfg
from .db import connect
from .extract import norm

sys.path.insert(0, str(ROOT / "eval"))
from labels import path_labels       # noqa: E402
from metrics import same_value       # noqa: E402

BANK = Path(os.environ.get("FEWSHOT_BANK") or ROOT / cfg()["paths"]["out"] / "fewshot_bank.jsonl")
_lock = threading.Lock()
_bank: list[dict] | None = None


def _snippet(doc_id: str) -> str:
    ex = cfg()["extract"]
    body = docs.head_tail(docs.load(doc_id), ex["max_chars"], ex["tail_chars"])
    return body[: cfg()["fewshot"]["snippet_chars"]]


def _approved(snapshot: dict, row: dict) -> dict | None:
    """The output to show ({field: value}) if this dev extraction is clean, else None."""
    fields = snapshot["fields"]
    filled = {f: v for f, v in fields.items() if v.get("value") not in (None, "", [])}
    if not filled or any(v.get("status") != "ok" for v in filled.values()):
        return None
    for f, gold in path_labels(row["source"], row["key"]).items():
        if f in fields and not same_value(gold, (fields[f] or {}).get("value")):
            return None
    return {f: (v.get("value") if v.get("value") not in ("", []) else None, v.get("quote")) for f, v in fields.items()}


def build(max_per_kind: int | None = None, seed: int = 7, from_jsonl: str | None = None) -> dict:
    """Bank from dev extractions in Postgres (default) or from an experiment's metadata.jsonl."""
    max_per_kind = max_per_kind or cfg()["fewshot"]["bank_per_kind"]
    rows = docs.sample_rows()
    if from_jsonl:
        snaps = [json.loads(l) for l in open(from_jsonl)]
    else:
        with connect() as c:
            snaps = [r["snapshot"] for r in c.execute("SELECT snapshot FROM metadata_snapshots")]
    by_kind: dict[str, list] = {}
    for s in snaps:
        r = rows.get(s["doc_id"])
        if not r or r["split"] != "dev":
            continue
        out = _approved(s, r)
        if out:
            by_kind.setdefault(s["kind"], []).append((s, out))
    rng = random.Random(seed)
    items = []
    for kind, lst in by_kind.items():
        rng.shuffle(lst)
        # keep both orgs represented so the nearest pick has same-org candidates
        per_org: dict[str, list] = {}
        for s, out in lst:
            per_org.setdefault(s["org_id"], []).append((s, out))
        chosen = []
        while len(chosen) < max_per_kind and any(per_org.values()):
            for o in sorted(per_org):
                if per_org[o] and len(chosen) < max_per_kind:
                    chosen.append(per_org[o].pop())
        for s, out in chosen:
            snip = _snippet(s["doc_id"])
            # Show a value only when its proof quote is inside the snippet the example shows; otherwise
            # null, so an example never teaches the model to state values it cannot see.
            low = norm(snip)
            shown = {f: (v if v is not None and q and norm(q)[:80] in low else None) for f, (v, q) in out.items()}
            if not any(v is not None for v in shown.values()):
                continue
            items.append({"org_id": s["org_id"], "doc_id": s["doc_id"], "kind": kind, "snippet": snip,
                          "output": shown})
    embs = llm.embed([i["snippet"] for i in items], task="SEMANTIC_SIMILARITY", stage="fewshot_bank",
                     run_id="fewshot-bank") if items else []
    BANK.parent.mkdir(parents=True, exist_ok=True)
    with open(BANK, "w") as f:
        for i, e in zip(items, embs):
            f.write(json.dumps({**i, "embedding": [round(x, 5) for x in e]}) + "\n")
    global _bank
    _bank = None
    return {"examples": len(items), "kinds": len({i["kind"] for i in items}),
            "dev_docs_checked": sum(len(v) for v in by_kind.values())}


def bank() -> list[dict]:
    global _bank
    with _lock:
        if _bank is None:
            _bank = [json.loads(l) for l in open(BANK)] if BANK.exists() else []
            for b in _bank:
                v = np.asarray(b["embedding"], dtype=np.float32)
                b["_vec"] = v / (np.linalg.norm(v) or 1.0)
    return _bank


def pick(kind: str, org_id: str, doc_id: str, doc_text: str | None = None, run_id=None) -> list[dict]:
    """Fixed examples for the kind (stable prefix) + nearest same-kind, same-org example(s)."""
    fc = cfg()["fewshot"]
    pool = [b for b in bank() if b["kind"] == kind and b["org_id"] == org_id and b["doc_id"] != doc_id]
    if not pool:
        return []
    # Fixed: the first N in bank order for (kind, org); identical for every document of the kind.
    fixed = pool[: fc["fixed_per_kind"]]
    rest = pool[fc["fixed_per_kind"]:]
    near = []
    if rest and fc["nearest"] > 0:
        q = doc_text if doc_text is not None else _snippet(doc_id)
        v = np.asarray(llm.embed([q[: fc["snippet_chars"]]], task="SEMANTIC_SIMILARITY", stage="fewshot_pick",
                                 run_id=run_id)[0], dtype=np.float32)
        v = v / (np.linalg.norm(v) or 1.0)
        rest = sorted(rest, key=lambda b: -float(b["_vec"] @ v))
        near = rest[: fc["nearest"]]
    return [{"snippet": b["snippet"], "output": b["output"], "doc_id": b["doc_id"]} for b in fixed + near]


if __name__ == "__main__":
    if sys.argv[1:2] == ["build"]:
        print(build(from_jsonl=sys.argv[2] if len(sys.argv) > 2 else None))
    else:
        print(__doc__)
