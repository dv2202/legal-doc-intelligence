"""Read models for the web UI: documents, schemas and results, all as structured JSON.

Every function that touches documents takes the caller's org and filters by it in code.
"""
import csv
import functools
import json
import re
import time
from pathlib import Path

from rapidfuzz import fuzz

from conqr import docs, schemas
from conqr.config import ROOT, cfg
from conqr.db import conn

OUT = ROOT / cfg()["paths"]["out"]


# ------------------------------------------------------------------ orgs and documents
@functools.lru_cache(maxsize=1)
def _parse_rows() -> dict[str, dict]:
    p = OUT / "parse_results.csv"
    if not p.exists():
        return {}
    with p.open(newline="") as f:
        return {r["key"]: r for r in csv.DictReader(f)}


def primaries(org_id: str) -> list[dict]:
    return [r for r in docs.sample_rows().values() if r["is_primary"] == "1" and r["org"] == org_id]


def orgs() -> list[dict]:
    counts: dict[str, int] = {}
    for r in docs.sample_rows().values():
        if r["is_primary"] == "1":
            counts[r["org"]] = counts.get(r["org"], 0) + 1
    return [{"org_id": o, "files": n} for o, n in sorted(counts.items())]


def _titles(org_id: str, doc_ids: list[str] | None = None) -> dict[str, str]:
    q = "SELECT doc_id, value FROM metadata_values WHERE org_id=%s AND field='title' AND status='ok'"
    args: list = [org_id]
    if doc_ids is not None:
        q += " AND doc_id = ANY(%s)"
        args.append(doc_ids)
    with conn() as c:
        return {r["doc_id"]: str(r["value"]) for r in c.execute(q, args).fetchall()}


def _ok_counts(org_id: str) -> dict[str, int]:
    """doc_id -> number of fields stored with status ok (only documents that went through extraction)."""
    with conn() as c:
        rows = c.execute("""SELECT doc_id, count(*) FILTER (WHERE status='ok') AS n FROM metadata_values
                            WHERE org_id=%s GROUP BY doc_id""", (org_id,)).fetchall()
    return {r["doc_id"]: r["n"] for r in rows}


def _doc_row(r: dict, titles: dict[str, str], ok: dict[str, int]) -> dict:
    pr = _parse_rows().get(r["key"], {})
    n = pr.get("n_pages")
    return {"doc_id": r["key"], "title": titles.get(r["key"]) or r["key"].rsplit("/", 1)[-1],
            "kind": r["kind"], "family": schemas.family_of_kind(r["kind"]),
            "n_pages": int(n) if n and n.isdigit() else None,
            "extracted": r["key"] in ok, "fields_ok": ok.get(r["key"], 0)}


def search_docs(org_id: str, q: str, limit: int = 20) -> list[dict]:
    rows = primaries(org_id)
    ok = _ok_counts(org_id)
    q = (q or "").strip()
    if not q:
        # Default list: an even spread over extracted files, so the first click shows values.
        pool = sorted((r for r in rows if r["key"] in ok), key=lambda r: r["key"]) or sorted(rows, key=lambda r: r["key"])
        rows = pool[:: max(1, len(pool) // limit)][:limit]
        return [_doc_row(r, _titles(org_id, [r["key"] for r in rows]), ok) for r in rows]
    titles = _titles(org_id)
    ql = q.lower()
    scored = []
    for r in rows:
        k = r["key"]
        if ql in k.lower():
            scored.append((100.0, r))
            continue
        t = titles.get(k)
        s = fuzz.token_set_ratio(ql, t.lower()) if t else 0.0
        if ql in r["kind"].lower():
            s = max(s, 80.0)
        if s >= 70:
            scored.append((s, r))
    scored.sort(key=lambda x: (-x[0], x[1]["key"] not in ok, x[1]["key"]))
    return [_doc_row(r, titles, ok) for _, r in scored[:limit]]


def _fields_of(row) -> dict:
    return row["fields"] if isinstance(row["fields"], dict) else json.loads(row["fields"])


def _layers(kind: str) -> dict[str, str]:
    """field name -> core | family | type, for the kind's current field list."""
    out = {}
    core = schemas.latest("core")
    if core:
        out.update({f["name"]: "core" for f in _fields_of(core)["fields"]})
    fam = schemas.latest(schemas.family_of_kind(kind))
    if fam:
        out.update({f["name"]: "family" for f in _fields_of(fam)["fields"] if f["name"] not in out})
    t = schemas.latest(schemas.type_schema_id(kind))
    if t:
        out.update({f["name"]: "type" for f in _fields_of(t).get("add", [])})
    return out


def doc_detail(org_id: str, doc_id: str, max_pages: int = 200) -> dict | None:
    r = docs.sample_rows().get(doc_id)
    if not r or r["org"] != org_id:
        return None
    d = docs.load(doc_id)
    if d and d.get("org_id") != org_id:
        return None
    kind = r["kind"]
    fields, label = schemas.fields_for(kind)
    layers = _layers(kind)
    with conn() as c:
        vals = {v["field"]: v for v in c.execute(
            """SELECT DISTINCT ON (field) field, value, quote, page, status, source, schema_version
               FROM metadata_values WHERE org_id=%s AND doc_id=%s ORDER BY field, version DESC""",
            (org_id, doc_id)).fetchall()}
    out_fields = []
    for f in fields:
        v = vals.pop(f["name"], None)
        out_fields.append(_field_row(f["name"], layers.get(f["name"], "family"), v))
    for name, v in vals.items():                         # values from an older schema version
        out_fields.append(_field_row(name, "older schema", v))
    with conn() as c:
        r2 = c.execute("SELECT schema_version FROM metadata_values WHERE org_id=%s AND doc_id=%s LIMIT 1",
                       (org_id, doc_id)).fetchone()
    pages = [{"n": n, "text": t} for n, t in list(docs.pages(d).items())[:max_pages]] if d else []
    return {"doc_id": doc_id, "org_id": org_id, "kind": kind, "family": schemas.family_of_kind(kind),
            "schema_version": (r2 or {}).get("schema_version"), "current_schema": label,
            "fields": out_fields, "pages": pages, "n_pages": len(docs.pages(d)) if d else 0}


def _field_row(name: str, layer: str, v: dict | None) -> dict:
    value = v["value"] if v else None
    if isinstance(value, str) and value[:1] in "[{":
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            pass
    return {"name": name, "layer": layer, "value": value, "quote": v["quote"] if v else None,
            "page": v["page"] if v else None, "status": v["status"] if v else "not extracted",
            "source": v.get("source") if v else None}


# ------------------------------------------------------------------ schemas
def _slug(kind: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", kind.lower()).strip("-")


def _decisions(run: dict) -> list[dict]:
    out = []
    for x in run.get("decisions", []):
        prop = x.get("proposal")
        proof = x.get("proof") or {}
        out.append({"change": x.get("change"), "field": x.get("field"), "proposal": prop,
                    "proof": {"doc_id": proof.get("doc_id"), "quote": proof.get("quote")},
                    "reason": x.get("reason"), "fill": x.get("fill"), "quote_ok": x.get("quote_ok"),
                    "agreement": x.get("agreement"), "decision": x.get("decision"), "why": x.get("why")})
    return out


def _load(p: Path) -> dict | None:
    try:
        return json.loads(p.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def schemas_view() -> dict:
    t = schemas.templates()
    fams = [{"name": n, "description": s.get("description", ""), "fields": s["fields"],
             "publisher_fields": s.get("publisher_fields", [])} for n, s in t["families"].items()]
    min_dev = cfg().get("type_agent", {}).get("min_dev_docs", 20)
    kinds: dict[str, dict] = {}
    for r in docs.sample_rows().values():
        if r["is_primary"] != "1":
            continue
        k = kinds.setdefault(r["kind"], {"dev": 0, "test": 0})
        k[r["split"]] = k.get(r["split"], 0) + 1
    tdir, bdir = OUT / "schema_runs" / "types", OUT / "schema_runs" / "types_buggy"
    types, acc, rej, cost = [], 0, 0, 0.0
    for kind, n in sorted(kinds.items(), key=lambda x: (schemas.family_of_kind(x[0]), -x[1]["dev"])):
        slug = _slug(kind)
        cur, old = _load(tdir / f"{slug}.json"), _load(bdir / f"{slug}.json")
        trow = schemas.latest(schemas.type_schema_id(kind))
        entry = {"kind": kind, "family": schemas.family_of_kind(kind), "slug": slug, "dev_files": n["dev"],
                 "test_files": n["test"], "version": trow["version"] if trow else None,
                 "approved_by": trow["approved_by"] if trow else None,
                 "decisions": [], "template_stats": {}, "cost_usd": 0.0, "n_tests": 0, "before_fix": None,
                 "pending_rerun": False, "note": None}
        if cur is None and old is None:
            entry.update(status="inherited",
                         note=f"too few dev files ({n['dev']} < {min_dev}): uses the family template unchanged")
            types.append(entry)
            continue
        entry["status"] = "agent"
        run = cur if cur and "decisions" in cur else old
        if cur and "decisions" not in cur:
            entry.update(pending_rerun=True,
                         note="re-run after the list-field fix was blocked by the API spend cap; "
                              "decisions shown are from before the fix")
        elif old and cur and old.get("decisions") != cur.get("decisions"):
            entry["before_fix"] = _decisions(old)
        if run:
            entry["decisions"] = _decisions(run)
            entry["template_stats"] = {f: {"fill": s.get("fill"), "quote_ok": s.get("quote_ok"),
                                           "agreement": s.get("agreement")}
                                       for f, s in ((run.get("final_test") or {}).get("per_field") or {}).items()
                                       if s.get("in_template")}
            entry["n_tests"] = run.get("n_tests", 0)
            entry["cost_usd"] = round(sum(float((x or {}).get("cost_usd") or 0) for x in (cur, old)), 4)
            acc += sum(d["decision"] == "accepted" for d in entry["decisions"])
            rej += sum(d["decision"] == "rejected" for d in entry["decisions"])
            cost += entry["cost_usd"]
        types.append(entry)
    return {"core": t["core"], "families": fams, "types": types,
            "totals": {"cost_usd": round(cost, 2), "accepted": acc, "rejected": rej,
                       "agent_types": sum(x["status"] == "agent" for x in types),
                       "inherited_types": sum(x["status"] == "inherited" for x in types)}}


# ------------------------------------------------------------------ results
def _md_tables(text: str) -> dict[str, list[dict]]:
    """Markdown tables keyed by the nearest heading or bold label above them."""
    out, label, rows, header = {}, "", None, None
    for line in text.splitlines() + [""]:
        s = line.strip()
        if s.startswith("|"):
            cells = [c.strip().strip("*") for c in s.strip("|").split("|")]
            if header is None:
                header, rows = cells, []
            elif all(set(c) <= set("-: ") for c in cells):
                continue
            else:
                rows.append(dict(zip(header, cells)))
            continue
        if header is not None:
            key = label
            i = 2
            while key in out:
                key, i = f"{label} ({i})", i + 1
            out[key] = rows
            header, rows = None, None
        if s.startswith("#"):
            label = s.lstrip("#").strip()
        elif s.startswith("**") and s.endswith("**"):
            label = s.strip("*").strip()
    return out


def _bullets(text: str, section: str) -> list[str]:
    m = re.search(rf"^## {re.escape(section)}.*?(?=^## |\Z)", text, re.S | re.M)
    return [l[2:].strip() for l in (m.group(0).splitlines() if m else []) if l.startswith("- ")]


def _num(s):
    if s is None:
        return None
    m = re.search(r"-?\d[\d,]*(?:\.\d+)?(%?)", str(s))
    if not m:
        return None
    v = float(m.group(0).rstrip("%").replace(",", ""))
    return round(v / 100, 4) if m.group(1) else v


def results_view() -> dict:
    rep_p = ROOT / "eval" / "reports" / "latest.md"
    rep = rep_p.read_text() if rep_p.exists() else ""
    tabs = _md_tables(rep)
    parse = {r["Measure"]: _num(r["Value"]) for r in tabs.get("Parsing", [])}
    edge = [{"edge_case": r["Edge case"], "files": _num(r["Files"]), "pass": _num(r["Pass"])}
            for r in tabs.get("Pass rate by edge case", [])]
    cls = {r["Measure"]: _num(r["Value"]) for r in tabs.get("Classification (path hidden)", [])}
    weak = [{"kind": r["Kind"], "f1": _num(r["F1"])} for r in tabs.get("Weakest kinds", [])]
    ext_rows = next((v for k, v in tabs.items() if k.startswith("Against path labels")), [])
    per_field = [{"field": r["Field"], "precision": _num(r["Precision"]), "recall": _num(r["Recall"]),
                  "f1": _num(r["F1"]), "files": _num(r["Files"])} for r in ext_rows]
    eb = _bullets(rep, "Metadata extraction")
    m_f1 = next((re.search(r"([\d.]+)%", b) for b in eb if b.startswith("Overall F1")), None)
    overall = round(float(m_f1.group(1)) / 100, 4) if m_f1 else None
    m_in = next((re.search(r"([\d.]+)% on the ([\d,]+)", b) for b in eb if "whose field is in the file's schema" in b), None)
    in_schema = round(float(m_in.group(1)) / 100, 4) if m_in else None
    mq = next((re.search(r"([\d.]+)% of ([\d,]+)", b) for b in eb if b.startswith("Proof quotes")), None)
    quotes = {"rate": round(float(mq.group(1)) / 100, 4), "values": int(mq.group(2).replace(",", ""))} if mq else None
    review = next((_num(b) for b in eb if b.startswith("Values sent to review")), None)
    rag = None
    rag_rows = next((v for k, v in tabs.items() if k.startswith("RAG")), None)
    if rag_rows:
        rag = rag_rows
    rag_notes = _bullets(rep, "RAG and answering")

    tr_p = OUT / "extraction_trust.md"
    tr = tr_p.read_text() if tr_p.exists() else ""
    m_cons = re.search(r"Overall: ([\d,]+) of ([\d,]+) model values \(([\d.]+)%\)", tr)
    m_agree = re.search(r"agreed on (\d+) of (\d+) \(([\d.]+)%\)", tr)
    ttabs = _md_tables(tr)
    trust = {"value_in_quote": {"ok": _num(m_cons.group(1)), "total": _num(m_cons.group(2)),
                                "rate": round(float(m_cons.group(3)) / 100, 4)} if m_cons else None,
             "self_agreement": {"agree": int(m_agree.group(1)), "both_filled": int(m_agree.group(2)),
                                "rate": round(float(m_agree.group(3)) / 100, 4)} if m_agree else None,
             "consistency_by_field": [{"field": r.get("Field"), "values": _num(r.get("Values")),
                                       "consistent": _num(r.get("Consistent"))}
                                      for k, v in ttabs.items() if "follow from its own quote" in k for r in v],
             "silver_by_source": [{"field": r.get("Field"), "source": r.get("Value source"),
                                   "values": _num(r.get("Values")), "accuracy": _num(r.get("Accuracy"))}
                                  for k, v in ttabs.items() if "Silver accuracy" in k for r in v]}

    with conn() as c:
        o = c.execute("""SELECT count(*) pages, count(DISTINCT doc_id) files FROM ocr_queue""").fetchone()
        costs = c.execute("""SELECT stage, round(sum(cost_usd)::numeric, 4) usd, count(*) calls FROM cost_log
                             GROUP BY stage ORDER BY sum(cost_usd) DESC""").fetchall()
    ocr_price = cfg().get("ocr", {}).get("usd_per_page", 0.002)
    ocr = {"pages": o["pages"], "files": o["files"], "est_usd": round(o["pages"] * ocr_price, 2)}

    pj_p = OUT / "perf" / "projection_100k.md"
    pj = pj_p.read_text() if pj_p.exists() else ""
    ptabs = _md_tables(pj)
    by_src = next((v for k, v in ptabs.items() if k.startswith("Stage 1")), [])
    wall = next((v for k, v in ptabs.items() if k.startswith("Wall-clock")), [])
    storage = _bullets(pj, "Storage")
    measured = _bullets(pj, "Measured sample run")
    projection = {"by_source": [{"source": r.get("Source"), "files": _num(r.get("Files")), "mb": _num(r.get("MB")),
                                 "parse_cpu": r.get("Parse CPU time"), "pages": _num(r.get("Pages (est.)")),
                                 "ocr_pages": _num(r.get("OCR pages (est.)")), "ocr_usd": _num(r.get("OCR cost"))}
                                for r in by_src],
                  "wall_time": [{"workers": _num(r.get("Workers")), "download": r.get("Download speed"),
                                 "cpu_bound": r.get("CPU-bound time"), "network_bound": r.get("Network-bound time"),
                                 "expected": r.get("Expected wall time")} for r in wall],
                  "storage": storage, "measured": measured}

    idx = None
    runs = sorted((OUT / "index").glob("index-*.json"))
    done = OUT / "index" / "done.txt"
    if done.exists():
        idx = {"files_indexed": sum(1 for l in done.read_text().splitlines() if l.strip()),
               "primaries": sum(1 for r in docs.sample_rows().values() if r["is_primary"] == "1"),
               "last_run": _load(runs[-1]) if runs else None}

    return {"generated_at": time.strftime("%Y-%m-%d %H:%M"),
            "report_run_at": (re.search(r"Run at (.+)", rep).group(1) if re.search(r"Run at (.+)", rep) else None),
            "parse": {**parse, "edge_cases": edge,
                      "notes": _bullets(rep, "Parsing")},
            "classify": {**cls, "weakest": weak},
            "extraction": {"per_field": per_field, "overall_f1": overall, "in_schema_f1": in_schema,
                           "quotes_found": quotes, "review": review},
            "trust": trust, "rag": rag, "rag_notes": rag_notes, "ocr": ocr, "index": idx,
            "cost_by_stage": [{"stage": r["stage"], "usd": float(r["usd"]), "calls": r["calls"]} for r in costs],
            "cost_total_usd": round(sum(float(r["usd"]) for r in costs), 2),
            "projection_100k": projection}
