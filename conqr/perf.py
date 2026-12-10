"""Time and cost log, kept apart from the eval outputs, for sizing the 100,000-file run.

out/perf/timings.jsonl   one line per file per stage:
    {"ts", "run_id", "stage", "child_id", "pid", "doc_id", "org_id", "source", "lane", "status",
     "bytes", "pages", "ocr_pages", "fetch_ms", "wait_ms", "work_ms", "cost_usd"}
out/perf/runs.jsonl      one line per run: wall time, workers, files, bytes, throughput, status counts

Lines are appended with O_APPEND in one write each, so several worker processes can share the file.
"""
import json
import os
import time
from pathlib import Path

from .config import ROOT, cfg


def perf_dir() -> Path:
    p = ROOT / cfg()["paths"]["out"] / "perf"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _append(name: str, row: dict) -> None:
    line = (json.dumps(row, ensure_ascii=False, default=str) + "\n").encode()
    fd = os.open(perf_dir() / name, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
    try:
        os.write(fd, line)
    finally:
        os.close(fd)


def log_timing(**row) -> None:
    _append("timings.jsonl", {"ts": round(time.time(), 3), "pid": os.getpid(), **row})


def log_run(**row) -> None:
    _append("runs.jsonl", {"ts": round(time.time(), 3), **row})
