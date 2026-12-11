"""Run every RAG eval case through ask() and write out/rag_answers.jsonl (the eval contract).

Resumable: cases already in the output are skipped. The answer cache is off here, so latency and cost are
real. Each case is asked as its own org.

    uv run python pipeline/answer_eval.py [--cases eval/cases/rag_cases.jsonl] [--limit N] [--route search]
"""
import argparse
import collections
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from conqr.ask import ask                                # noqa: E402
from conqr.config import ROOT, cfg                       # noqa: E402
from conqr.perf import log_run                           # noqa: E402

FIELDS = ("case_id", "route", "answer", "citations", "retrieved", "not_found", "asked_user", "latency_ms",
          "cost_usd", "plan", "filter", "error")


def jl(p):
    p = Path(p)
    return [json.loads(x) for x in p.open()] if p.exists() else []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", nargs="*", default=["eval/cases/rag_cases.jsonl", "eval/cases/rag_route2.jsonl"])
    ap.add_argument("--out", default=str(ROOT / cfg()["paths"]["out"] / "rag_answers.jsonl"))
    ap.add_argument("--limit", type=int)
    ap.add_argument("--route")
    ap.add_argument("--run-id", default=f"answer-eval-{time.strftime('%Y%m%d-%H%M%S')}")
    a = ap.parse_args()
    cases = [c for p in a.cases for c in jl(ROOT / p) if c.get("question")]
    if a.route:
        cases = [c for c in cases if c["route"] == a.route]
    done = {x["case_id"] for x in jl(a.out)}
    todo = [c for c in cases if c["case_id"] not in done][: a.limit]
    print(f"{len(cases)} cases, {len(done)} done, {len(todo)} to run", flush=True)
    lock, t0 = threading.Lock(), time.time()
    stats = collections.Counter()
    cost = [0.0]

    def one(c):
        r = ask(c["question"], c["org"], case_id=c["case_id"], use_cache=False, run_id=a.run_id, actor="eval")
        return c, r

    with ThreadPoolExecutor(cfg()["rag"]["eval_concurrency"]) as ex, open(a.out, "a") as f:
        for c, r in ex.map(one, todo):
            with lock:
                f.write(json.dumps({k: r.get(k) for k in FIELDS}, default=str) + "\n")
                f.flush()
                stats[(c["route"], r["route"])] += 1
                cost[0] += r.get("cost_usd") or 0
    by = collections.defaultdict(dict)
    for (want, got), n in stats.items():
        by[want][got] = n
    for want, got in sorted(by.items()):
        print(f"{want:14s} -> {dict(got)}")
    print(f"cost ${cost[0]:.3f}, {time.time() - t0:.0f}s")
    log_run(run_id=a.run_id, stage="answer_eval", cases=len(todo), cost_usd=round(cost[0], 4),
            seconds=round(time.time() - t0, 1))


if __name__ == "__main__":
    main()
