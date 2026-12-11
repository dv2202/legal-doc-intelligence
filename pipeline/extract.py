"""Stage 2 steps 2-5: pick the field list, extract with proof, validate, store.

For each parsed primary: fields = core + family (+ type fields) at the latest published versions; publisher
fields first (no model call); Gemini for the rest (opening + closing pages only); code validation; one retry
with high thinking for failed fields; still failing -> review queue. Results go to Postgres (one row per
value + JSON snapshot) and out/metadata.jsonl. Resumable: documents already done for this extraction
version are skipped. Stops at cost.max_usd_per_run.

    uv run python pipeline/extract.py --split test        # eval files first
    uv run python pipeline/extract.py                     # everything else

Experiments (no database writes; results to <dir>/metadata.jsonl, which eval/run_eval.py --out <dir> scores):
    uv run python pipeline/extract.py --split test --sample 300 --jsonl-dir out/exp/base
    uv run python pipeline/extract.py --split test --sample 300 --jsonl-dir out/exp/fewshot --fewshot
The --sample subset is seeded and stratified by kind, so both runs see the same documents.
"""
import argparse
import collections
import json
import random
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from conqr import docs, llm, publisher, schemas      # noqa: E402
from conqr.costlog import BudgetExceeded  # noqa: E402
from conqr.config import ROOT, cfg                   # noqa: E402
from conqr.db import connect                         # noqa: E402
from conqr.extract import extract_doc                # noqa: E402
from conqr.perf import log_run, log_timing           # noqa: E402


def stratified(items: list[dict], n: int, seed: int = 13) -> list[dict]:
    """Seeded subset of about n documents, proportional by kind, at least one per kind."""
    by_kind = collections.defaultdict(list)
    for r in sorted(items, key=lambda r: r["doc_id"]):
        by_kind[r["kind"]].append(r)
    rng = random.Random(seed)
    total = len(items) or 1
    out = []
    for kind in sorted(by_kind):
        lst = by_kind[kind]
        rng.shuffle(lst)
        out += lst[: max(1, round(n * len(lst) / total))]
    return sorted(out, key=lambda r: r["doc_id"])


def todo(split: str | None, limit: int | None, sample: int | None = None,
         done: set[str] | None = None) -> list[dict]:
    """Documents to extract. done=None: skip those already stored for this extraction version."""
    ev = cfg()["extraction_version"]
    with connect() as c:
        rows = c.execute("""SELECT p.doc_id, p.org_id, p.lane, f.kind, f.split FROM parse_results p
                            JOIN files f USING (doc_id)
                            WHERE p.is_primary AND p.status='pass' AND p.lane <> 'metadata'""").fetchall()
        if done is None:
            done = {r["doc_id"] for r in c.execute(
                "SELECT doc_id FROM metadata_snapshots WHERE snapshot->>'extraction_version'=%s", (ev,))}
    items = [r for r in rows if not split or r["split"] == split]
    if sample:
        items = stratified(items, sample)          # chosen before skipping, so resumes keep the same subset
    items = [r for r in items if r["doc_id"] not in done]
    items.sort(key=lambda r: r["doc_id"])
    return items[:limit] if limit else items


def store(c, item: dict, result: dict, schema_version: str):
    ev = cfg()["extraction_version"]
    doc_id, org = item["doc_id"], item["org_id"]
    with c.transaction():
        c.execute("DELETE FROM metadata_values WHERE doc_id=%s AND version=1", (doc_id,))
        for f, v in result.items():
            c.execute("""INSERT INTO metadata_values (org_id, doc_id, version, field, value, quote, page, status,
                         source, schema_version, extraction_version) VALUES (%s,%s,1,%s,%s,%s,%s,%s,%s,%s,%s)""",
                      (org, doc_id, f, json.dumps(v["value"]) if isinstance(v["value"], list) else
                       (None if v["value"] is None else str(v["value"])), v.get("quote"),
                       v.get("page") if isinstance(v.get("page"), int) else None, v["status"], v.get("source"),
                       schema_version, ev))
            if v["status"] == "review":
                c.execute("""INSERT INTO review_queue (org_id, doc_id, stage, reason, detail)
                             VALUES (%s,%s,'extract',%s,%s)""",
                          (org, doc_id, f"{f}: {v.get('reason')}", json.dumps({"field": f, "value": v["value"],
                                                                               "quote": v.get("quote")})))
        snap = {"doc_id": doc_id, "org_id": org, "kind": item["kind"], "schema_version": schema_version,
                "extraction_version": ev,
                "fields": {f: {k: v.get(k) for k in ("value", "quote", "page", "status", "source", "reason")}
                           for f, v in result.items()}}
        c.execute("""INSERT INTO metadata_snapshots (org_id, doc_id, version, snapshot) VALUES (%s,%s,1,%s)
                     ON CONFLICT (doc_id, version) DO UPDATE SET snapshot=EXCLUDED.snapshot, created_at=now()""",
                  (org, doc_id, json.dumps(snap, default=str)))


def export():
    out = ROOT / cfg()["paths"]["out"] / "metadata.jsonl"
    with connect() as c, open(out, "w") as f:
        for r in c.execute("SELECT snapshot FROM metadata_snapshots ORDER BY doc_id"):
            s = r["snapshot"]
            f.write(json.dumps({k: s[k] for k in ("doc_id", "org_id", "kind", "schema_version", "fields")},
                               default=str) + "\n")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["dev", "test"])
    ap.add_argument("--limit", type=int)
    ap.add_argument("--run-id", default=None)
    ap.add_argument("--sample", type=int, help="seeded subset of about N documents, stratified by kind")
    ap.add_argument("--kind", help="only documents of this kind")
    ap.add_argument("--fewshot", action="store_true", help="show approved dev examples (out/fewshot_bank.jsonl)")
    ap.add_argument("--jsonl-dir", help="experiment mode: write <dir>/metadata.jsonl only, no database writes")
    a = ap.parse_args()
    run_id = a.run_id or (f"extract-{a.split or 'all'}" + ("-fewshot" if a.fewshot else "")
                          + (f"-s{a.sample}" if a.sample else ""))
    jpath = None
    if a.jsonl_dir:
        jpath = Path(a.jsonl_dir) / "metadata.jsonl"
        jpath.parent.mkdir(parents=True, exist_ok=True)
        seen = {json.loads(l)["doc_id"] for l in open(jpath)} if jpath.exists() else set()
        items = todo(a.split, a.limit, a.sample, done=seen)
    else:
        items = todo(a.split, a.limit, a.sample)
    if a.kind:
        items = [r for r in items if r["kind"] == a.kind]
    if a.fewshot:
        from conqr import fewshot
        if not fewshot.bank():
            sys.exit("no few-shot bank: run  uv run python -m conqr.fewshot build  after a dev extraction")
    cap = cfg()["cost"]["max_usd_per_run"]
    print(f"{run_id}: {len(items)} documents to extract (cap ${cap}, fewshot={'on' if a.fewshot else 'off'}"
          f"{', jsonl ' + str(jpath) if jpath else ''})", flush=True)

    spent = [0.0]
    lock = threading.Lock()
    stop = threading.Event()
    counts = collections.Counter()
    t0 = time.time()

    def one(item):
        if stop.is_set():
            return item, None, 0.0, "stopped"
        t = time.time()
        try:
            fields, sv = schemas.fields_for(item["kind"])
            pub = publisher.publisher_fields(item["doc_id"], item["lane"])
            exs = None
            if a.fewshot:
                from conqr import fewshot
                exs = fewshot.pick(item["kind"], item["org_id"], item["doc_id"], run_id=run_id)
            res, usd = extract_doc(item["doc_id"], item["org_id"], fields, pub, run_id, examples=exs)
            if exs is not None:
                sv += f"+fewshot{len(exs)}"
            return item, (res, sv), usd, int((time.time() - t) * 1000)
        except llm.LLMError as e:
            return item, None, 0.0, f"llm error: {e}"
        except BudgetExceeded as e:                 # raised inside any paid call once the run passes the cap
            stop.set()
            return item, None, 0.0, f"budget: {e}"

    done = 0
    with connect() as c, ThreadPoolExecutor(cfg()["models"]["concurrency"]) as ex:
        c.autocommit = True
        futs = [ex.submit(one, it) for it in items]
        for fut in as_completed(futs):
            item, out, usd, info = fut.result()
            with lock:
                spent[0] += usd
                if spent[0] > cap and not stop.is_set():
                    stop.set()
                    print(f"cost cap ${cap} reached: stopping (re-run to resume)", flush=True)
            if out is None:
                counts["error" if info != "stopped" else "stopped"] += 1
                continue
            res, sv = out
            if jpath:
                with open(jpath, "a") as jf:
                    jf.write(json.dumps({"doc_id": item["doc_id"], "org_id": item["org_id"], "kind": item["kind"],
                                         "schema_version": sv,
                                         "fields": {f: {k: v.get(k) for k in ("value", "quote", "page", "status",
                                                                              "source", "reason")}
                                                    for f, v in res.items()}}, default=str) + "\n")
            else:
                store(c, item, res, sv)
            for v in res.values():
                counts[v["status"]] += 1
            log_timing(run_id=run_id, stage="extract_doc", doc_id=item["doc_id"], org_id=item["org_id"],
                       kind=item["kind"], work_ms=info, cost_usd=round(usd, 6), n_fields=len(res),
                       fewshot=a.fewshot)
            done += 1
            if done % 100 == 0:
                print(f"{done}/{len(items)} docs, ${spent[0]:.2f}, {dict(counts)}", flush=True)
    publisher.save()
    path = jpath or export()
    el = time.time() - t0
    log_run(run_id=run_id, stage="extract", files=done, wall_s=round(el, 1), cost_usd=round(spent[0], 4),
            counts=dict(counts), concurrency=cfg()["models"]["concurrency"], fewshot=a.fewshot,
            sample=a.sample, split=a.split)
    print(f"done: {done} docs in {el / 60:.1f} min, ${spent[0]:.2f}; field statuses {dict(counts)} -> {path}", flush=True)


if __name__ == "__main__":
    main()
