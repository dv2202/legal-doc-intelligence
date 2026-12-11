"""Human audit of free-text metadata fields (parties, judges, court, title, governing law ...).

Dates and identifiers are scored against path labels (silver). Free-text fields have no free answer key,
so a person checks a random sample: each row shows the value, its proof quote and page; mark correct y/n.
About 150 rows take ~45 minutes and give a precision estimate per field with a 95% interval.

    uv run python scripts/audit_sheet.py                       # -> out/audit/text_fields_todo.csv
    uv run python scripts/audit_sheet.py --metadata out/exp/fewshot/metadata.jsonl --n 150
    uv run python scripts/audit_sheet.py --score [--csv out/audit/text_fields_todo.csv]
                                                               # -> out/audit/text_fields_report.md

Marking rules: y = the value is what the document states for this field (lists: every item belongs and
none important is missing); n = wrong, partial, or a different field's value. Use the note column freely.
"""
import argparse
import collections
import csv
import json
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "out" / "audit"
TODO = OUT / "text_fields_todo.csv"
REPORT = OUT / "text_fields_report.md"

# Not free text: identifiers, numbers, codes, enums and dates are checked by format rules and silver labels.
NOT_TEXT = {"cnr_number", "case_id", "case_number", "docket_number", "neutral_citation", "notification_number",
            "exhibit_number", "file_number", "sec_file_number", "issue_number", "volume", "year", "number",
            "form_type", "legislation_type", "language", "amount", "ticker_symbol", "gazette_part", "citations"}
COLS = ["row_id", "doc_id", "kind", "field", "value", "quote", "page", "correct", "note"]


def is_text(field: str, value) -> bool:
    if field in NOT_TEXT or field.endswith("_date") or field.endswith("_number"):
        return False
    if isinstance(value, list):
        return bool(value) and all(isinstance(v, str) for v in value)
    return isinstance(value, str) and not value.replace(",", "").replace(".", "").isdigit()


def make(metadata: Path, n: int, seed: int) -> None:
    # field -> kind -> candidate rows
    pool: dict[str, dict[str, list]] = collections.defaultdict(lambda: collections.defaultdict(list))
    for line in open(metadata):
        m = json.loads(line)
        for f, v in m.get("fields", {}).items():
            if not isinstance(v, dict) or v.get("status") != "ok" or v.get("source") == "publisher":
                continue
            if is_text(f, v.get("value")):
                pool[f][m["kind"]].append({"doc_id": m["doc_id"], "kind": m["kind"], "field": f,
                                           "value": v["value"], "quote": v.get("quote") or "",
                                           "page": v.get("page")})
    if not pool:
        sys.exit(f"no filled free-text values in {metadata}")
    rng = random.Random(seed)
    for kinds in pool.values():
        for lst in kinds.values():
            rng.shuffle(lst)
    # Equal share per field (capped by what exists), then round-robin across kinds inside each field,
    # so rare kinds are seen too; leftover share goes to fields with more values.
    quota = {f: 0 for f in pool}
    sizes = {f: sum(len(l) for l in kinds.values()) for f, kinds in pool.items()}
    left = n
    while left > 0 and any(quota[f] < sizes[f] for f in pool):
        for f in sorted(pool, key=lambda f: -sizes[f]):
            if left and quota[f] < sizes[f]:
                quota[f] += 1
                left -= 1
    rows = []
    for f in sorted(pool):
        queues = [collections.deque(l) for _, l in sorted(pool[f].items())]
        took = 0
        while took < quota[f]:
            for q in queues:
                if q and took < quota[f]:
                    rows.append(q.popleft())
                    took += 1
    rng.shuffle(rows)                        # mixed order, so the marker is not primed field by field
    OUT.mkdir(parents=True, exist_ok=True)
    with open(TODO, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS)
        w.writeheader()
        for i, r in enumerate(rows, 1):
            v = r["value"]
            w.writerow({"row_id": i, "doc_id": r["doc_id"], "kind": r["kind"], "field": r["field"],
                        "value": json.dumps(v, ensure_ascii=False) if isinstance(v, list) else v,
                        "quote": r["quote"], "page": r["page"], "correct": "", "note": ""})
    per = collections.Counter(r["field"] for r in rows)
    print(f"{len(rows)} rows -> {TODO}")
    print("per field:", dict(sorted(per.items())))


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 0.0
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def score(path: Path) -> None:
    rows = list(csv.DictReader(open(path)))
    marked = [r for r in rows if r["correct"].strip().lower()[:1] in ("y", "n")]
    if not marked:
        sys.exit(f"no rows marked y/n in {path}")
    by = collections.defaultdict(lambda: [0, 0])
    for r in marked:
        ok = r["correct"].strip().lower().startswith("y")
        by[r["field"]][0] += ok
        by[r["field"]][1] += 1
    k = sum(v[0] for v in by.values())
    n = len(marked)
    lines = ["# Free-text field audit", "",
             f"{n} of {len(rows)} sampled values marked by a person. Precision = share marked correct; "
             "interval = Wilson 95%.", "",
             "| Field | Correct | Marked | Precision | 95% interval |", "| --- | --- | --- | --- | --- |"]
    for f, (kk, nn) in sorted(by.items(), key=lambda x: x[1][0] / x[1][1]):
        lo, hi = wilson(kk, nn)
        lines.append(f"| {f} | {kk} | {nn} | {kk / nn:.0%} | {lo:.0%}–{hi:.0%} |")
    lo, hi = wilson(k, n)
    lines += [f"| **all** | {k} | {n} | **{k / n:.0%}** | {lo:.0%}–{hi:.0%} |", ""]
    wrong = [r for r in marked if r["correct"].strip().lower().startswith("n")]
    if wrong:
        lines += ["## Marked wrong", "", "| Field | Kind | Value | Note |", "| --- | --- | --- | --- |"]
        for r in wrong:
            lines.append(f"| {r['field']} | {r['kind']} | {r['value'][:80].replace('|', '/')} | "
                         f"{r['note'].replace('|', '/')} |")
    OUT.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n")
    print("\n".join(lines[:len(by) + 7]))
    print(f"-> {REPORT}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--metadata", default=str(ROOT / "out" / "metadata.jsonl"))
    ap.add_argument("--n", type=int, default=150)
    ap.add_argument("--seed", type=int, default=5)
    ap.add_argument("--score", action="store_true")
    ap.add_argument("--csv", default=str(TODO))
    a = ap.parse_args()
    if a.score:
        score(Path(a.csv))
    else:
        if TODO.exists() and any(r["correct"].strip() for r in csv.DictReader(open(TODO))):
            sys.exit(f"{TODO} already has marks; move it away before making a new sheet")
        make(Path(a.metadata), a.n, a.seed)


if __name__ == "__main__":
    main()
