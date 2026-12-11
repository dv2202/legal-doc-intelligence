"""No-model tests for the HTTP API the web UI uses (docs/API.md).

Every model call is stubbed; a test fails if a paid call is attempted. Needs Postgres, OpenSearch and the
parsed sample (local services), no API key.

    uv run python tests/test_api.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fastapi.testclient import TestClient               # noqa: E402

from api.app import app                                   # noqa: E402
from conqr import ask, docs, llm                          # noqa: E402
from conqr.db import conn                                 # noqa: E402

FAILS = []
A, B = {"X-Org-Id": "org_a"}, {"X-Org-Id": "org_b"}
TRACE_ORDER = ["cache", "router", "filter", "gate1", "gate2", "retrieval", "answer", "citation_check", "total"]


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


def no_model(*a, **k):
    raise AssertionError("a paid model call was attempted")


llm.generate_json = no_model
llm.embed = no_model


def stub_router(plan):
    def f(question, org_id, run_id):
        return {"scope": "many", "intent": "find", "field": None, "entities": {}, "search_query": question,
                "keywords": "", **plan}, 0.0
    ask.route_question = f


def in_order(steps):
    idx = [TRACE_ORDER.index(s) for s in steps if s in TRACE_ORDER]
    return idx == sorted(idx)


def fixture():
    with conn() as c:
        rows = c.execute("""SELECT a.doc_id, a.value AS case_number FROM metadata_values a
                            JOIN metadata_values b USING (doc_id)
                            WHERE a.org_id='org_a' AND a.field='case_number' AND a.status='ok'
                              AND b.field='order_date' AND b.status='ok' ORDER BY a.doc_id LIMIT 50""").fetchall()
    for r in rows:
        cand, _ = ask.metadata_filter("org_a", {"case_number": r["case_number"]})
        if cand == {r["doc_id"]}:
            return r
    raise SystemExit("no unique fixture found")


def main():
    c = TestClient(app)
    fx = fixture()
    d = fx["doc_id"]

    # --- health, orgs, auth
    check("GET /health", c.get("/health").status_code == 200)
    o = c.get("/orgs").json()
    check("GET /orgs lists both orgs with file counts",
          {x["org_id"] for x in o} == {"org_a", "org_b"} and all(x["files"] > 0 for x in o), str(o))
    check("unknown org -> 403", c.get("/docs/search", headers={"X-Org-Id": "org_x"}).status_code == 403)
    check("missing org header -> 403", c.get("/docs/search").status_code == 403)

    # --- docs search
    r = c.get("/docs/search", params={"q": ""}, headers=A).json()
    check("empty search returns up to 20 org_a docs", 0 < len(r) <= 20 and
          all(docs.sample_rows()[x["doc_id"]]["org"] == "org_a" for x in r))
    check("search row shape", set(r[0]) >= {"doc_id", "title", "kind", "family", "n_pages"}, str(r[0]))
    r = c.get("/docs/search", params={"q": d.rsplit("/", 1)[-1]}, headers=A).json()
    check("search by file name finds the doc", any(x["doc_id"] == d for x in r))
    r = c.get("/docs/search", params={"q": d.rsplit("/", 1)[-1]}, headers=B).json()
    check("org_b search never returns the org_a doc", all(x["doc_id"] != d for x in r))

    # --- doc detail + isolation
    r = c.get(f"/doc/{d}", headers=A)
    j = r.json()
    check("GET /doc returns the doc", r.status_code == 200 and j["doc_id"] == d)
    check("doc shape", set(j) >= {"doc_id", "org_id", "kind", "family", "schema_version", "fields", "pages"})
    f = {x["name"]: x for x in j["fields"]}
    check("fields carry layer/value/quote/page/status",
          all(set(x) >= {"name", "layer", "value", "quote", "page", "status"} for x in j["fields"]))
    check("case_number value and layer", f.get("case_number", {}).get("status") == "ok" and
          f["case_number"]["layer"] in ("family", "type"), str(f.get("case_number")))
    check("title is a core field", f.get("title", {}).get("layer") == "core")
    check("pages have n and text", j["pages"] and set(j["pages"][0]) == {"n", "text"})
    check("org_b cannot read an org_a doc (404)", c.get(f"/doc/{d}", headers=B).status_code == 404)
    check("unknown doc -> 404", c.get("/doc/raw/nope.pdf", headers=A).status_code == 404)

    # --- schemas
    s = c.get("/schemas").json()
    check("schemas: 6 families with fields", len(s["families"]) == 6 and all(x["fields"] for x in s["families"]))
    check("schemas: core fields", {x["name"] for x in s["core"]} >= {"title", "document_date"})
    t = {x["kind"]: x for x in s["types"]}
    check("schemas: every kind listed", len(t) == len({r["kind"] for r in docs.sample_rows().values()
                                                       if r["is_primary"] == "1"}))
    check("schemas: agent and inherited types",
          any(x["status"] == "agent" for x in t.values()) and any(x["status"] == "inherited" for x in t.values()))
    agent = [x for x in t.values() if x["decisions"]]
    check("schemas: decision shape", agent and set(agent[0]["decisions"][0]) >= {
        "change", "field", "proposal", "proof", "reason", "fill", "quote_ok", "agreement", "decision", "why"})
    check("schemas: totals", set(s["totals"]) >= {"cost_usd", "accepted", "rejected"})

    # --- results
    res = c.get("/results").json()
    check("results: sections", set(res) >= {"parse", "classify", "extraction", "trust", "rag", "ocr",
                                             "cost_by_stage", "projection_100k"})
    check("results: parse numbers", res["parse"].get("Primary files") == 4171, str(res["parse"])[:200])
    check("results: extraction per field", len(res["extraction"]["per_field"]) > 0)
    check("results: ocr", res["ocr"]["pages"] > 0 and res["ocr"]["files"] > 0)
    check("results: cost by stage", res["cost_by_stage"] and "usd" in res["cost_by_stage"][0])

    # --- ask: stored field (no model), trace in order
    stub_router({"scope": "single", "intent": "fact", "field": "order_date",
                 "entities": {"case_number": fx["case_number"]}})
    with conn() as cc:
        cc.execute("DELETE FROM answer_cache WHERE org_id='org_a'")
    q = f"What is the order date of {fx['case_number']}?"
    r = c.post("/ask", json={"question": q}, headers=A)
    j = r.json()
    steps = [x["step"] for x in j["trace"]]
    check("ask -> metadata_fact", r.status_code == 200 and j["route"] == "metadata_fact", str(j.get("route")))
    check("ask response keys", set(j) >= {"route", "answer", "citations", "trace", "plan", "filter",
                                          "latency_ms", "cost_usd", "cache_hit"})
    check("trace steps for a stored field",
          steps[:6] == ["cache", "router", "filter", "gate1", "gate2", "total"], str(steps))
    check("trace in contract order", in_order(steps), str(steps))
    tr = {x["step"]: x for x in j["trace"]}
    check("gate1 one_file, gate2 stored_field", tr["gate1"]["detail"]["decision"] == "one_file" and
          tr["gate2"]["detail"]["decision"] == "stored_field")
    check("filter detail has how/candidates/sample", tr["filter"]["detail"]["candidates"] == 1 and
          d in tr["filter"]["detail"]["sample"])
    check("total detail", set(tr["total"]["detail"]) == {"cost_usd", "latency_ms", "model_calls"})
    check("every step has ms", all(isinstance(x["ms"], int) for x in j["trace"]))

    # --- ask again -> cache hit with the stored trace marked cached
    j2 = c.post("/ask", json={"question": q}, headers=A).json()
    st2 = [x["step"] for x in j2["trace"]]
    check("second ask is a cache hit", j2["cache_hit"] is True and j2["trace"][0]["detail"]["hit"] is True)
    check("cached trace keeps the stored steps marked cached",
          "gate2" in st2 and all(x["detail"].get("cached") for x in j2["trace"] if x["step"] not in ("cache", "total")),
          str(st2))

    # --- ask: several matches for a single-file question -> ask_user
    stub_router({"scope": "single", "intent": "question", "entities": {"kind": "Indian High Court judgment / order"}})
    j = c.post("/ask", json={"question": "Summarise the Indian high court order"}, headers=A).json()
    tr = {x["step"]: x for x in j["trace"]}
    check("ask_user with gate1 ask_user", j["route"] == "ask_user" and j["asked_user"] and
          tr["gate1"]["detail"]["decision"] == "ask_user", str(j["route"]))

    # --- check all over the confirm threshold -> cost estimate, nothing read
    stub_router({"scope": "many", "intent": "check_all", "condition": "grants bail",
                 "entities": {"kind": "Indian High Court judgment / order"}})
    j = c.post("/ask", json={"question": "Which Indian HC orders grant bail?"}, headers=A).json()
    tr = {x["step"]: x for x in j["trace"]}
    n = tr["filter"]["detail"]["candidates"] or 0
    if n > 200:
        check("check_all over 200 files asks to confirm with a cost estimate",
              j["route"] == "list_all" and j["asked_user"] and "$" in j["answer"] and
              tr["gate2"]["detail"]["decision"] == "check_all", j["answer"][:120])
    else:
        print(f"SKIP check_all confirm (only {n} candidate files)")

    # --- org_b asking about the org_a case: never sees it
    stub_router({"scope": "single", "intent": "fact", "field": "order_date",
                 "entities": {"case_number": fx["case_number"]}})
    search_calls = []
    orig = ask.Ctx.hybrid

    def fake_hybrid(self, query, **kw):
        search_calls.append(kw)
        return []
    ask.Ctx.hybrid = fake_hybrid
    j = c.post("/ask", json={"question": q}, headers=B).json()
    ask.Ctx.hybrid = orig
    tr = {x["step"]: x for x in j["trace"]}
    sample = tr["filter"]["detail"]["sample"]
    check("org_b: the org_a file is never a candidate, citation or retrieved file",
          d not in sample and all(x["doc_id"] != d for x in j["citations"]) and d not in (j["retrieved"] or []))
    check("org_b: every candidate belongs to org_b",
          all(docs.sample_rows()[x]["org"] == "org_b" for x in sample), str(sample))
    if tr["gate1"]["detail"]["decision"] == "no_match_search":
        check("org_b: no match -> search, empty retrieval -> not found",
              j["not_found"] and tr["retrieval"]["detail"]["hits"] == [])

    print()
    print("ALL PASSED" if not FAILS else f"{len(FAILS)} FAILED: {FAILS}")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
