"""Orchestrator 1 stand-in for Step Functions Distributed Map: Stage 1 Parse.

Keys are split into child runs of `orchestrator.child_run_size` files, run on a process pool.
Each file's outcome goes to run_state and parse_results, so a crashed or stopped run resumes
where it stopped (re-run with the same --run-id). Same input (list of keys) and output
(parsed JSON + results) as the AWS version.

    uv run python pipeline/run.py --run-id parse-1            # all 5,007 sample files
    uv run python pipeline/run.py --run-id dev1 --limit 300   # quick try
    uv run python pipeline/run.py --run-id parse-1 --retry    # redo temporary errors
"""
import argparse
import collections
import csv
import json
import os
import random
import signal
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from conqr import source                                              # noqa: E402
from conqr.config import ROOT, cfg, data_root, path                   # noqa: E402
from conqr.db import connect                                          # noqa: E402
from conqr.intake import UnsafeArchive, idem_key, lane_for, primary_flags, sniff   # noqa: E402
from conqr.normalise import parsed_path, write_doc                    # noqa: E402
from conqr.parsers import ParseError, parse_file                      # noqa: E402
from conqr.perf import log_run, log_timing                             # noqa: E402


FORCE = os.environ.get("CONQR_FORCE") == "1"   # re-parse even when the idempotency key was seen


class Timeout(Exception):
    pass


def _alarm(signum, frame):
    raise Timeout("parse timeout")


# ------------------------------------------------------------------ plan

def load_items(limit: int | None, keys: list[str] | None, seed: int = 7) -> list[dict]:
    with open(path("sample"), newline="") as f:
        rows = list(csv.DictReader(f))
    fams = collections.defaultdict(list)
    for r in rows:
        fams[r["family"]].append(r)
    items = []
    for fam, files in fams.items():
        flags = primary_flags(files)
        for r in files:
            items.append({"key": r["key"], "org_id": r["org"], "family": fam, "source": r["source"],
                          "role": r["role"], "ext": r["ext"], "size": int(r["size_bytes"]),
                          "is_primary": flags[r["key"]]})
    if keys:
        ks = set(keys)
        items = [i for i in items if i["key"] in ks]
    if limit:
        random.Random(seed).shuffle(items)
        items = items[:limit]
    # Biggest files first so the long tail does not sit at the end of the run.
    items.sort(key=lambda i: -i["size"])
    return items


def todo(run_id: str, items: list[dict], retry: bool) -> list[dict]:
    with connect() as c:
        done = {r["doc_id"]: r["status"] for r in c.execute(
            "SELECT doc_id, status FROM run_state WHERE run_id=%s AND stage='parse'", (run_id,))}
    redo = {"temporary_error"} if retry else set()
    return [i for i in items if i["key"] not in done or done[i["key"]] in redo or done[i["key"]] == "running"]


# ------------------------------------------------------------------ one file

def process(item: dict, fetched, run_id: str, c) -> dict:
    """Parse one file. fetched = (path, sha256, from_cache) or an exception from the fetch."""
    t0 = time.time()
    key, org = item["key"], item["org_id"]
    res = {"doc_id": key, "org_id": org, "family": item["family"], "is_primary": item["is_primary"],
           "status": "pass", "lane": None, "real_type": None, "n_pages": 0, "ocr_pages": 0,
           "n_blocks": 0, "n_chars": 0, "error": None}
    tmp_path = None
    try:
        if isinstance(fetched, Exception):
            raise fetched
        p, sha, from_cache = fetched
        tmp_path = None if from_cache else p
        with open(p, "rb") as f:
            head = f.read(4096)
        real = sniff(head)
        lane = lane_for(real, item["role"], item["ext"])
        res.update(real_type=real, lane=lane)
        if real != {"htm": "html"}.get(item["ext"], item["ext"]) and lane != "metadata":
            res["error"] = f"ext {item['ext']} but bytes are {real}"

        ik = idem_key(org, sha, cfg()["pipeline_version"])
        seen = c.execute("SELECT 1 FROM idempotency_keys WHERE idem_key=%s", (ik,)).fetchone()
        prev = c.execute("SELECT * FROM parse_results WHERE doc_id=%s", (key,)).fetchone()
        if not FORCE and seen and prev and prev["status"] == "pass" and (lane == "metadata" or parsed_path(key).exists()):
            res.update({k: prev[k] for k in ("status", "lane", "real_type", "n_pages", "ocr_pages",
                                              "n_blocks", "n_chars", "error")})
            res["skipped"] = True
            res["ms"] = int((time.time() - t0) * 1000)
            return res

        size_mb = item["size"] / 2**20
        oc = cfg()["orchestrator"]
        if size_mb > oc["per_file_max_mb"]:
            raise ParseError(f"file is {size_mb:.0f} MB, over the cap")
        signal.alarm(int(oc["per_file_timeout_s"] + 2 * size_mb))
        try:
            out = parse_file(p, lane, real)
        finally:
            signal.alarm(0)

        version = 1
        if lane == "metadata":
            c.execute("""INSERT INTO companion_metadata (doc_id, org_id, family, kind, data)
                         VALUES (%s,%s,%s,%s,%s) ON CONFLICT (doc_id) DO UPDATE SET data=EXCLUDED.data""",
                      (key, org, item["family"], out.companion.get("type", "metadata"),
                       json.dumps(out.companion)))
            c.execute("UPDATE files SET status='parsed', sha256=%s, updated_at=now() WHERE doc_id=%s", (sha, key))
        else:
            b = out.builder
            extra = {"notes": out.notes} if out.notes else {}
            if out.companion:
                extra["package_metadata"] = out.companion
            write_doc(key, org, version, sha, b, extra)
            res.update(n_pages=out.n_pages, ocr_pages=len(out.ocr), n_blocks=len(b.blocks),
                       n_chars=sum(len(x["text"]) for x in b.blocks))
            if out.ocr:
                cached = source.keep_file(key, p)      # links expire: keep bytes for the OCR batch
                tmp_path = None
                c.execute("DELETE FROM ocr_queue WHERE doc_id=%s AND version=%s AND status='pending'",
                          (key, version))
                with c.cursor().copy("COPY ocr_queue (org_id, doc_id, version, page_no, reason, char_count,"
                                     " junk_ratio, word_ratio, cached_path) FROM STDIN") as cp:
                    for o in out.ocr:
                        cp.write_row((org, key, version, o.page_no, o.reason, o.metrics["chars"],
                                      o.metrics["junk_ratio"], o.metrics["word_ratio"], str(cached)))
            if not b.blocks and out.ocr:
                res.update(status="temporary_error", error="awaiting_ocr: every page needs OCR")
                fstatus = "needs_ocr"
            elif not b.blocks:
                res.update(status="permanent_error", error="no text found")
                fstatus = "failed"
            else:
                fstatus = "partial" if out.ocr else "parsed"
            c.execute("""INSERT INTO file_versions (doc_id, version, org_id, content_hash, pipeline_version,
                         status, parsed_path) VALUES (%s,%s,%s,%s,%s,%s,%s)
                         ON CONFLICT (doc_id, version) DO UPDATE SET content_hash=EXCLUDED.content_hash,
                         status=EXCLUDED.status, parsed_path=EXCLUDED.parsed_path""",
                      (key, version, org, sha, cfg()["pipeline_version"],
                       "ready" if fstatus in ("parsed", "partial") else "processing", str(parsed_path(key))))
            c.execute("UPDATE files SET status=%s, sha256=%s, version=%s, updated_at=now() WHERE doc_id=%s",
                      (fstatus, sha, version, key))
        if res["status"] == "pass":
            c.execute("INSERT INTO idempotency_keys (idem_key, org_id, doc_id) VALUES (%s,%s,%s)"
                      " ON CONFLICT DO NOTHING", (ik, org, key))
    except source.TemporaryError as e:
        res.update(status="temporary_error", error=f"fetch: {e}")
    except (source.PermanentError, ParseError, UnsafeArchive) as e:
        res.update(status="permanent_error", error=str(e)[:300])
    except Timeout:
        res.update(status="permanent_error", error="timeout")
    except Exception as e:  # noqa: BLE001  any parser crash is a permanent error for this file only
        res.update(status="permanent_error", error=f"{type(e).__name__}: {str(e)[:250]}")
    finally:
        if tmp_path and Path(tmp_path).exists():
            Path(tmp_path).unlink()
    res["ms"] = int((time.time() - t0) * 1000)
    return res


def save(c, run_id: str, child_id: int, res: dict):
    c.execute("""INSERT INTO parse_results (doc_id, org_id, family, status, lane, real_type, is_primary, n_pages,
                 ocr_pages, n_blocks, n_chars, error, run_id, ms) VALUES
                 (%(doc_id)s,%(org_id)s,%(family)s,%(status)s,%(lane)s,%(real_type)s,%(is_primary)s,%(n_pages)s,
                  %(ocr_pages)s,%(n_blocks)s,%(n_chars)s,%(error)s,%(run_id)s,%(ms)s)
                 ON CONFLICT (doc_id) DO UPDATE SET status=EXCLUDED.status, lane=EXCLUDED.lane,
                 real_type=EXCLUDED.real_type, is_primary=EXCLUDED.is_primary, n_pages=EXCLUDED.n_pages,
                 ocr_pages=EXCLUDED.ocr_pages, n_blocks=EXCLUDED.n_blocks, n_chars=EXCLUDED.n_chars,
                 error=EXCLUDED.error, run_id=EXCLUDED.run_id, ms=EXCLUDED.ms, updated_at=now()""",
              {**res, "run_id": run_id})
    st = "skipped" if res.get("skipped") else ("done" if res["status"] == "pass" else res["status"])
    c.execute("""INSERT INTO run_state (run_id, child_id, doc_id, org_id, stage, status, attempts, error,
                 started_at, finished_at) VALUES (%s,%s,%s,%s,'parse',%s,1,%s,now(),now())
                 ON CONFLICT (run_id, doc_id, stage) DO UPDATE SET status=EXCLUDED.status,
                 attempts=run_state.attempts+1, error=EXCLUDED.error, finished_at=now()""",
              (run_id, child_id, res["doc_id"], res["org_id"], st, res["error"]))


# ------------------------------------------------------------------ child run

def child_run(run_id: str, child_id: int, items: list[dict]) -> dict:
    """One child run: fetch ahead on threads, parse in this process, record each file."""
    signal.signal(signal.SIGALRM, _alarm)
    tmpdir = Path(tempfile.mkdtemp(prefix=f"child{child_id}-", dir=data_root() / "tmp"))
    counts = collections.Counter()
    failed: list[dict] = []
    ahead = cfg()["source"]["prefetch"]

    def get(item):
        t = time.time()
        try:
            r = source.fetch_to_file(item["key"], tmpdir / str(abs(hash(item["key"]))))
        except Exception as e:  # noqa: BLE001
            r = e
        return r, int((time.time() - t) * 1000)

    with connect() as c, ThreadPoolExecutor(ahead) as pool:
        c.autocommit = True
        futs = {}
        for i in range(min(ahead, len(items))):
            futs[i] = pool.submit(get, items[i])
        for i, item in enumerate(items):
            tw = time.time()
            fetched, fetch_ms = futs.pop(i).result()
            wait_ms = int((time.time() - tw) * 1000)      # time this worker sat idle on the network
            if i + ahead < len(items):
                futs[i + ahead] = pool.submit(get, items[i + ahead])
            with c.transaction():
                res = process(item, fetched, run_id, c)
                save(c, run_id, child_id, res)
            log_timing(run_id=run_id, stage="parse", child_id=child_id, doc_id=item["key"],
                       org_id=item["org_id"], source=item["source"], lane=res["lane"], status=res["status"],
                       skipped=bool(res.get("skipped")), bytes=item["size"], pages=res["n_pages"],
                       ocr_pages=res["ocr_pages"], fetch_ms=fetch_ms, wait_ms=wait_ms, work_ms=res["ms"],
                       cost_usd=0.0)
            counts["skipped" if res.get("skipped") else res["status"]] += 1
            if res["status"] != "pass":
                failed.append({"doc_id": item["key"], "status": res["status"], "error": res["error"]})
    try:
        tmpdir.rmdir()
    except OSError:
        pass
    # ResultWriter stand-in: one JSON result per child run, as Distributed Map writes to S3.
    rdir = ROOT / cfg()["paths"]["out"] / "runs" / run_id
    rdir.mkdir(parents=True, exist_ok=True)
    (rdir / f"child-{child_id:04d}.json").write_text(json.dumps(
        {"run_id": run_id, "child_id": child_id, "items": len(items), "counts": dict(counts),
         "failed": failed}, indent=1))
    return dict(counts)


# ------------------------------------------------------------------ export

def export_results(out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    with connect() as c:
        rows = c.execute("SELECT * FROM parse_results ORDER BY doc_id").fetchall()
    with open(out_dir / "parse_results.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["key", "family", "status", "lane", "is_primary", "n_pages", "ocr_pages", "error"])
        for r in rows:
            w.writerow([r["doc_id"], r["family"], r["status"], r["lane"], int(r["is_primary"]),
                        r["n_pages"], r["ocr_pages"], r["error"] or ""])
    return len(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--keys", help="file with one key per line")
    ap.add_argument("--processes", type=int, default=cfg()["orchestrator"]["processes"])
    ap.add_argument("--retry", action="store_true", help="redo files that ended in temporary_error")
    ap.add_argument("--force", action="store_true", help="re-parse files already parsed with this pipeline version")
    a = ap.parse_args()
    if a.force:
        os.environ["CONQR_FORCE"] = "1"                # inherited by the worker processes

    (data_root() / "tmp").mkdir(parents=True, exist_ok=True)
    keys = [l.strip() for l in open(a.keys)] if a.keys else None
    items = todo(a.run_id, load_items(a.limit, keys), a.retry)
    size = cfg()["orchestrator"]["child_run_size"]
    # Deal files round-robin so every child run gets a mix of big and small files.
    n_children = max(1, -(-len(items) // size))
    children = [items[i::n_children] for i in range(n_children)]
    total_mb = sum(i["size"] for i in items) / 2**20
    print(f"run {a.run_id}: {len(items)} files ({total_mb:.0f} MB) in {n_children} child runs "
          f"on {a.processes} processes", flush=True)

    t0 = time.time()
    tolerated = cfg()["orchestrator"]["tolerated_failure_pct"]
    totals = collections.Counter()
    done = 0
    with ProcessPoolExecutor(a.processes) as ex:
        futs = {ex.submit(child_run, a.run_id, i, ch): i for i, ch in enumerate(children) if ch}
        for fut in as_completed(futs):
            try:
                counts = fut.result()
            except Exception as e:  # noqa: BLE001  a crashed child is resumed by re-running
                print(f"child {futs[fut]} crashed: {type(e).__name__}: {e}", flush=True)
                continue
            totals.update(counts)
            done += sum(counts.values())
            # ToleratedFailurePercentage: stop the map run when too many files fail for real.
            hard = totals["permanent_error"] + sum(v for k, v in totals.items() if k == "temporary_error")
            if done >= 200 and hard / done * 100 > tolerated:
                print(f"failure rate {100 * hard / done:.1f}% is over the tolerated {tolerated}%: "
                      "stopping; fix the cause and re-run the same --run-id to resume", flush=True)
                for f in futs:
                    f.cancel()
                break
            el = time.time() - t0
            print(f"child {futs[fut]:3d} done | {done}/{len(items)} files | {dict(totals)} | "
                  f"{60 * done / el:.0f} files/min", flush=True)

    el = time.time() - t0
    n = export_results(ROOT / cfg()["paths"]["out"])
    rate = 60 * done / el if el else 0
    print(f"finished in {el / 60:.1f} min, {rate:.0f} files/min ({total_mb / max(el, 1):.1f} MB/s); "
          f"parse_results.csv has {n} rows", flush=True)
    log_run(run_id=a.run_id, stage="parse", processes=a.processes, prefetch=cfg()["source"]["prefetch"],
            child_run_size=size, child_runs=n_children, files=done, bytes=int(total_mb * 2**20),
            wall_s=round(el, 1), files_per_min=round(rate, 1), mb_per_s=round(total_mb / max(el, 1), 2),
            counts=dict(totals))
    with connect() as c:
        c.autocommit = True
        c.execute("INSERT INTO audit_log (actor, action, detail) VALUES ('pipeline', 'parse_run', %s)",
                  (json.dumps({"run_id": a.run_id, "files": done, "minutes": round(el / 60, 2),
                               "files_per_min": round(rate), "counts": dict(totals)}),))


if __name__ == "__main__":
    main()
