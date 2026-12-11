"""How far can we trust the extracted metadata? Writes out/extraction_trust.md.

1. Silver accuracy per field (path labels the model never saw), split by where the value came from
   (publisher metadata vs model), so publisher fields do not inflate the model's score.
2. Value-quote consistency: does the value actually appear in (or follow from) its own proof quote?
   A real quote with a wrong value is the failure the quote check alone cannot catch.
3. Self-agreement: re-extract a random sample with the stronger setting and count disagreements.
4. Review and absent rates per field.

    uv run python scripts/extraction_trust.py [--agree-sample 40]
"""
import argparse
import collections
import datetime as dt
import json
import random
import re
import sys
from pathlib import Path

from rapidfuzz import fuzz

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))
from metrics import same_value                        # noqa: E402

from conqr import docs, llm, schemas                 # noqa: E402
from conqr.config import ROOT, cfg                   # noqa: E402
from conqr.extract import call, describe, norm       # noqa: E402

MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december"]


def value_in_quote(value, quote) -> bool | None:
    if value in (None, "", []) or not quote:
        return None
    q = norm(quote)
    vals = value if isinstance(value, list) else [value]
    for v in vals:
        v = str(v)
        try:                                           # dates: day, month and year must all be in the quote
            d = dt.date.fromisoformat(v)
            ok_year = str(d.year) in q or f"{d.year % 100:02d}" in q
            ok_month = (MONTHS[d.month - 1] in q or MONTHS[d.month - 1][:3] in q
                        or re.search(rf"(^|\D)0?{d.month}(\D|$)", q) is not None)
            ok_day = re.search(rf"(^|\D)0?{d.day}(st|nd|rd|th)?(\D|$)", q) is not None
            if not (ok_year and ok_month and ok_day):
                return False
            continue
        except ValueError:
            pass
        if fuzz.partial_ratio(norm(v), q) < 80:
            return False
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--agree-sample", type=int, default=40)
    a = ap.parse_args()
    meta = [json.loads(l) for l in open(ROOT / cfg()["paths"]["out"] / "metadata.jsonl")]
    by_doc = {m["doc_id"]: m for m in meta}
    silver = [json.loads(l) for l in open(ROOT / "eval/cases/extract_silver.jsonl")]

    L = ["# Can we trust the extracted metadata?", "", f"{len(meta):,} documents extracted.", ""]

    # 1. silver by source
    stats = collections.defaultdict(collections.Counter)
    for s in silver:
        m = by_doc.get(s["doc_id"])
        if not m:
            continue
        v = m["fields"].get(s["field"])
        src = (v or {}).get("source") or "-"
        key = (s["field"], src if v and v.get("value") not in (None, "", []) else "missing")
        if not v or v.get("value") in (None, "", []) or v.get("status") != "ok":
            stats[(s["field"], "not filled / review")]["n"] += 1
            continue
        stats[key]["n"] += 1
        stats[key]["right"] += same_value(v["value"], s["value"])
    L += ["## 1. Silver accuracy by field and value source", "",
          "Silver labels come from file paths the extractor never saw. 'Accuracy' = share of filled values that match.", "",
          "| Field | Value source | Values | Accuracy |", "| --- | --- | ---: | ---: |"]
    for (f, src), c in sorted(stats.items()):
        acc = f"{c['right'] / c['n']:.1%}" if src not in ("not filled / review",) and c["n"] else "—"
        L.append(f"| {f} | {src} | {c['n']} | {acc} |")
    L.append("")

    # 2. value-quote consistency (model values only)
    vq = collections.defaultdict(collections.Counter)
    bad_examples = []
    for m in meta:
        for f, v in m["fields"].items():
            if v.get("source") != "model" or v.get("status") != "ok":
                continue
            r = value_in_quote(v.get("value"), v.get("quote"))
            if r is None:
                continue
            vq[f]["n"] += 1
            vq[f]["ok"] += r
            if not r and len(bad_examples) < 12:
                bad_examples.append((m["doc_id"], f, v.get("value"), (v.get("quote") or "")[:160]))
    tot_n = sum(c["n"] for c in vq.values())
    tot_ok = sum(c["ok"] for c in vq.values())
    L += ["## 2. Does each value follow from its own quote?", "",
          f"Overall: {tot_ok:,} of {tot_n:,} model values ({tot_ok / max(tot_n, 1):.1%}) are found in their quote "
          "(dates: day, month and year present; text: fuzzy match ≥ 80).", "",
          "| Field | Values | Consistent |", "| --- | ---: | ---: |"]
    for f, c in sorted(vq.items(), key=lambda x: x[1]["ok"] / max(x[1]["n"], 1)):
        L.append(f"| {f} | {c['n']} | {c['ok'] / c['n']:.1%} |")
    L += ["", "Examples flagged (often paraphrased dates or names, worth a look):", ""]
    L += [f"- `{d}` **{f}** = {v!r} — quote: “{q}”" for d, f, v, q in bad_examples]
    L.append("")

    # 3. self-agreement
    rows = docs.sample_rows()
    sample = random.Random(5).sample(meta, min(a.agree_sample, len(meta)))
    agree = collections.Counter()
    disagreements = []
    cost = 0.0
    for m in sample:
        fields, _ = schemas.fields_for(m["kind"])
        fields = [f for f in fields if m["fields"].get(f["name"], {}).get("source") == "model"]
        doc = docs.load(m["doc_id"])
        ex = cfg()["extract"]
        try:
            raw, usd = call(fields, docs.head_tail(doc, ex["max_chars"], ex["tail_chars"]), "extractor_retry",
                            m["doc_id"], m["org_id"], "trust-agreement", "trust_check")
        except llm.LLMError:
            continue
        cost += usd
        for f in fields:
            v1 = m["fields"][f["name"]].get("value")
            v2 = (raw.get(f["name"]) or {}).get("value") if isinstance(raw.get(f["name"]), dict) else None
            if v1 in (None, "", []) and v2 in (None, "", []):
                agree["both empty"] += 1
            elif v1 in (None, "", []) or v2 in (None, "", []):
                agree["one empty"] += 1
            elif same_value(json.dumps(v1) if isinstance(v1, list) else v1,
                            json.dumps(v2) if isinstance(v2, list) else v2) or \
                    fuzz.token_set_ratio(norm(str(v1)), norm(str(v2))) >= 90:
                agree["same value"] += 1
            else:
                agree["different value"] += 1
                if len(disagreements) < 10:
                    disagreements.append((m["doc_id"], f["name"], v1, v2))
    both = agree["same value"] + agree["different value"]
    L += ["## 3. Self-agreement (second extraction, stronger setting)", "",
          f"{len(sample)} random documents re-extracted (${cost:.2f}). When both runs gave a value, they agreed on "
          f"{agree['same value']} of {both} ({agree['same value'] / max(both, 1):.1%}). "
          f"One run empty, the other not: {agree['one empty']}. Both empty: {agree['both empty']}.", ""]
    L += [f"- `{d}` **{f}**: {v1!r} vs {v2!r}" for d, f, v1, v2 in disagreements]
    L.append("")

    # 4. rates
    st = collections.defaultdict(collections.Counter)
    for m in meta:
        for f, v in m["fields"].items():
            st[f][v.get("status")] += 1
    L += ["## 4. Status per field", "", "| Field | ok | absent | review |", "| --- | ---: | ---: | ---: |"]
    for f, c in sorted(st.items(), key=lambda x: -sum(x[1].values())):
        L.append(f"| {f} | {c['ok']} | {c['absent']} | {c['review']} |")
    out = ROOT / cfg()["paths"]["out"] / "extraction_trust.md"
    out.write_text("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
