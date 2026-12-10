"""Read parsed documents and sample rows."""
import csv
import functools
import json

from .config import path
from .normalise import parsed_path


@functools.lru_cache(maxsize=1)
def sample_rows() -> dict[str, dict]:
    with open(path("sample"), newline="") as f:
        return {r["key"]: r for r in csv.DictReader(f)}


def load(doc_id: str) -> dict | None:
    p = parsed_path(doc_id)
    if not p.exists():
        return None
    return json.loads(p.read_text())


def text(doc: dict | None) -> str:
    if not doc:
        return ""
    return "\n".join(b["text"] for b in doc["blocks"])


def pages(doc: dict) -> dict[int, str]:
    """Page number -> text of that page."""
    out: dict[int, list[str]] = {}
    for b in doc["blocks"]:
        out.setdefault(b["page"], []).append(b["text"])
    return {n: "\n".join(v) for n, v in sorted(out.items())}


def head_tail(doc: dict, max_chars: int, tail_chars: int = 0) -> str:
    """Start of the document (and optionally its end), with [[page N]] markers."""
    pg = pages(doc)
    parts, used = [], 0
    for n, t in pg.items():
        if used >= max_chars:
            break
        chunk = t[: max_chars - used]
        parts.append(f"[[page {n}]]\n{chunk}")
        used += len(chunk)
    if tail_chars and pg:
        last_n = max(pg)
        first_n_used = [int(p.split("]]")[0].split()[-1]) for p in parts]
        if last_n not in first_n_used:
            parts.append(f"[[page {last_n}]]\n{pg[last_n][-tail_chars:]}")
    return "\n".join(parts)


def family_of(doc_id: str) -> str | None:
    from .schemas import family_of_kind
    r = sample_rows().get(doc_id)
    return family_of_kind(r["kind"]) if r else None
