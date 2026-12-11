"""Phase 8: chunk every parsed primary, embed the children, and write both to OpenSearch.

Children (embedded, searched) go to the versioned index behind the alias; parents (read by the answer
writer) go to <index>-parents. Resumable: finished doc_ids are appended to out/index/done.txt.
Files larger than `index.vector_max_doc_chars` get BM25 only (no vectors): they are register issues and
code volumes where exact terms carry the search, and they would otherwise hold ~40% of embedding cost.

    uv run python pipeline/index.py --limit 50            # smoke test
    uv run python pipeline/index.py                        # everything
    uv run python pipeline/index.py --estimate             # chunk counts and embedding cost, no calls
"""
import argparse
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from conqr import chunk, docs, llm, search             # noqa: E402
from conqr.config import ROOT, cfg                     # noqa: E402
from conqr.costlog import check_budget                 # noqa: E402
from conqr.perf import log_run                         # noqa: E402


def primaries() -> list[tuple[str, dict]]:
    rows = docs.sample_rows()
    return sorted((k, r) for k, r in rows.items() if r["is_primary"] == "1")


def titles() -> dict[str, str]:
    """Extracted titles where available (optional header enrichment; falls back to the first block)."""
    p = ROOT / cfg()["paths"]["out"] / "metadata.jsonl"
    out = {}
    if p.exists():
        for line in p.open():
            m = json.loads(line)
            t = (m.get("fields", {}).get("title") or {})
            if t.get("status") == "ok" and t.get("value"):
                out[m["doc_id"]] = str(t["value"])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int)
    ap.add_argument("--estimate", action="store_true")
    ap.add_argument("--run-id", default=f"index-{time.strftime('%Y%m%d-%H%M%S')}")
    a = ap.parse_args()
    ic = cfg()["index"]
    max_doc = ic.get("vector_max_doc_chars") or 10**12
    price = cfg()["models"]["pricing_usd_per_mtok"][cfg()["models"]["embedding"]]["input"]
    outdir = ROOT / cfg()["paths"]["out"] / "index"
    outdir.mkdir(parents=True, exist_ok=True)
    done_path = outdir / "done.txt"
    done = set(done_path.read_text().split("\n")) if done_path.exists() else set()
    todo = [(k, r) for k, r in primaries() if k not in done]
    if a.limit:
        todo = todo[: a.limit]
    tt = titles()

    if a.estimate:
        n_doc = n_child = n_parent = emb_chars = skip_chars = 0
        for k, r in todo:
            d = docs.load(k)
            if not d:
                continue
            ps, cs = chunk.chunk_doc(d, r["kind"], tt.get(k))
            n_doc += 1
            n_child += len(cs)
            n_parent += len(ps)
            c = sum(len(chunk.embed_text(x)) for x in cs)
            if len(docs.text(d)) > max_doc:
                skip_chars += c
            else:
                emb_chars += c
        print(json.dumps({"docs": n_doc, "children": n_child, "parents": n_parent,
                          "embed_tokens": emb_chars // 4, "bm25_only_tokens": skip_chars // 4,
                          "embed_cost_usd": round(emb_chars / 4 / 1e6 * price, 2),
                          "cost_if_all_embedded": round((emb_chars + skip_chars) / 4 / 1e6 * price, 2)}))
        return

    search.ensure_indexes()
    lock = threading.Lock()
    spent = [0.0]
    stats = {"docs": 0, "children": 0, "parents": 0, "embedded": 0, "bm25_only_docs": 0, "empty": 0, "errors": 0}
    t0 = time.time()

    def one(k, r):
        d = docs.load(k)
        if not d or not docs.text(d).strip():
            return k, "empty", 0, 0, 0
        ps, cs = chunk.chunk_doc(d, r["kind"], tt.get(k))
        embed = len(docs.text(d)) <= max_doc
        if embed:
            vecs = llm.embed([chunk.embed_text(c) for c in cs], task="RETRIEVAL_DOCUMENT", stage="index_embed",
                             run_id=a.run_id, batch=ic.get("embed_batch", 100))
            for c, v in zip(cs, vecs):
                c["vector"], c["has_vector"] = v, True
            usd = sum(len(chunk.embed_text(c)) for c in cs) / 4 / 1e6 * price
        else:
            for c in cs:
                c["has_vector"] = False
            usd = 0.0
        search.bulk(cs, ps)
        return k, "ok" if embed else "bm25_only", len(cs), len(ps), usd

    with ThreadPoolExecutor(ic.get("workers", 8)) as ex, done_path.open("a") as dl:
        futs = {ex.submit(one, k, r): k for k, r in todo}
        for i, f in enumerate(as_completed(futs), 1):
            try:
                k, status, nc, np_, usd = f.result()
            except Exception as e:                       # noqa: BLE001  (one bad file never stops the run)
                stats["errors"] += 1
                print(f"ERROR {futs[f]}: {type(e).__name__}: {str(e)[:200]}", flush=True)
                continue
            with lock:
                spent[0] += usd
                stats["docs"] += 1
                stats["children"] += nc
                stats["parents"] += np_
                stats["empty"] += status == "empty"
                stats["bm25_only_docs"] += status == "bm25_only"
                stats["embedded"] += nc if status == "ok" else 0
                dl.write(k + "\n")
                dl.flush()
            if i % 200 == 0:
                print(f"{i}/{len(todo)} docs, {stats['children']} children, ${spent[0]:.2f}, "
                      f"{time.time() - t0:.0f}s", flush=True)
            check_budget(spent[0])
    search.client().indices.refresh(index=",".join(search.names()[i] for i in (0, 2)))
    stats.update(cost_usd=round(spent[0], 3), seconds=round(time.time() - t0, 1))
    log_run(run_id=a.run_id, stage="index", **stats)
    (outdir / f"{a.run_id}.json").write_text(json.dumps(stats, indent=1))
    print(json.dumps(stats))


if __name__ == "__main__":
    main()
