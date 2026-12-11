"""No-model tests for the ask gate: cache, SQL filter, fuzzy matching, gates, citation check, metadata_fact.

The router and every model call are stubbed; a test fails if any paid call is attempted. Needs Postgres,
OpenSearch and the parsed sample (local services), no API key.

    uv run python tests/test_ask.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from conqr import ask, docs, llm                          # noqa: E402
from conqr.db import conn                                 # noqa: E402

ORG = "org_a"
FAILS = []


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
        p = {"scope": "many", "intent": "find", "field": None, "entities": {}, "search_query": question,
             "keywords": "", **plan}
        return p, 0.0
    ask.route_question = f


def pick_fixture():
    """A test-split Indian HC order in org_a with ok case_number + order_date, and a different-org doc."""
    with conn() as c:
        r = c.execute("""SELECT a.doc_id, a.value AS case_number, b.value AS order_date, b.quote, b.page
                         FROM metadata_values a JOIN metadata_values b USING (doc_id)
                         JOIN files f USING (doc_id)
                         WHERE a.org_id=%s AND a.field='case_number' AND a.status='ok'
                           AND b.field='order_date' AND b.status='ok' AND f.org_id=%s
                         ORDER BY a.doc_id LIMIT 50""", (ORG, ORG)).fetchall()
        other = c.execute("SELECT doc_id FROM files WHERE org_id='org_b' AND is_primary LIMIT 1").fetchone()["doc_id"]
    # a case number that is unique in the org
    for x in r:
        cand, _ = ask.metadata_filter(ORG, {"case_number": x["case_number"]})
        if cand == {x["doc_id"]}:
            return x, other
    raise SystemExit("no unique fixture found")


def main():
    fx, other_doc = pick_fixture()
    d = fx["doc_id"]
    print("fixture:", d, fx["case_number"], fx["order_date"])

    # --- fuzzy / normalised matching
    check("canon_norm strips honorifics and stop words",
          ask.canon_norm("The Hon'ble High Court of Judicature at Patna") == ask.canon_norm("HIGH COURT OF JUDICATURE AT PATNA"))
    vals, how = ask._canon_match("Patna High Court", ["HIGH COURT OF JUDICATURE AT PATNA", "THE GAUHATI HIGH COURT"])
    check("canonical fuzzy fallback finds the Patna court only", vals == {"HIGH COURT OF JUDICATURE AT PATNA"}, how)
    vals, how = ask._canon_match("Ministry of Mars", ["Ministry of Finance"])
    check("no close value -> no filter", vals is None, how)
    check("digits-only form", ask._digits("Cr.Misc. 2074/2012") == ask._digits("Criminal Miscellaneous No.2074 of 2012"))

    # --- SQL filter inside the org
    cand, how = ask.metadata_filter(ORG, {"case_number": fx["case_number"]})
    check("case number exact -> one file", cand == {d}, str(how))
    cand_b, _ = ask.metadata_filter("org_b", {"case_number": fx["case_number"]})
    check("same case number from org_b never returns the org_a file", d not in (cand_b or set()))
    cand, how = ask.metadata_filter(ORG, {"kind": "Indian High Court judgment / order", "year": fx["order_date"][:4]})
    check("kind + year filter includes the fixture", cand is not None and d in cand, str(how))
    cand, how = ask.metadata_filter(ORG, {"case_number": fx["case_number"], "year": "1901"})
    check("identifier pins the file, year ignored", cand == {d}, str(how))
    with conn() as c:
        owners = {r["org_id"] for r in c.execute("SELECT DISTINCT f.org_id FROM files f WHERE f.doc_id = ANY(%s)",
                                                 (list(ask.metadata_filter(ORG, {"kind": "Indian High Court judgment / order"})[0]),))}
    check("filter results are all in the user's org", owners == {ORG}, str(owners))

    # --- gate: one file + stored field -> metadata_fact, no model call
    stub_router({"scope": "single", "intent": "fact", "field": "order_date",
                 "entities": {"case_number": fx["case_number"]}})
    r = ask.ask("order date?", ORG, use_cache=False)
    check("metadata_fact route", r["route"] == "metadata_fact", r["route"])
    check("metadata_fact answer has the stored value", fx["order_date"] in r["answer"], r["answer"])
    check("metadata_fact cites the stored quote", r["citations"] and r["citations"][0]["quote"] == fx["quote"])
    check("metadata_fact costs nothing", r["cost_usd"] == 0.0, r["cost_usd"])

    # --- gate: single + several matches -> ask_user (a year with at least two such files in the org)
    hc = "Indian High Court judgment / order"
    busy_year = next(y for y in [fx["order_date"][:4]] + [str(y) for y in range(2025, 1990, -1)]
                     if len(ask.metadata_filter(ORG, {"kind": hc, "year": y})[0] or ()) >= 2)
    stub_router({"scope": "single", "intent": "question",
                 "entities": {"kind": hc, "year": busy_year}})
    r = ask.ask("summarise it", ORG, use_cache=False)
    check("single + many matches -> ask_user", r["route"] == "ask_user" and r["asked_user"], r["route"])

    # --- gate: many + list -> list_all from Postgres, no model call, citations checkable
    stub_router({"scope": "many", "intent": "list",
                 "entities": {"kind": "Indian High Court judgment / order", "year": fx["order_date"][:4]}})
    r = ask.ask("list them", ORG, use_cache=False)
    check("many + list -> list_all", r["route"] == "list_all" and not r["asked_user"], r["route"])
    check("list includes the fixture", d in r["retrieved"])
    check("many question never asks the user", not r["asked_user"])

    # --- gate: many + find with an identifier that matches nothing -> not found, no search call
    stub_router({"scope": "many", "intent": "find", "entities": {"case_number": "ZZ-NO-SUCH-999999-ZZ"}})
    ask.search.bm25 = lambda *a, **k: []                  # the text fallback finds nothing
    r = ask.ask("which files", ORG, use_cache=False)
    check("unknown identifier -> not found", r["not_found"] and not r["citations"], r["answer"])

    # --- citation check
    doc = docs.load(d)
    text = docs.text(doc)
    good = text[200:320]
    kept = ask.citation_check(ORG, [{"doc_id": d, "quote": good}], {d: text})
    check("citation: real quote kept, page from source", len(kept) == 1 and kept[0]["page"] >= 1)
    kept = ask.citation_check(ORG, [{"doc_id": d, "quote": "the court awarded ten million dollars to the moon"}], {d: text})
    check("citation: invented quote dropped", kept == [])
    kept = ask.citation_check(ORG, [{"doc_id": other_doc, "quote": good}], {other_doc: text})
    check("citation: other org's file dropped", kept == [])
    kept = ask.citation_check(ORG, [{"doc_id": d, "quote": good}], {})
    check("citation: file not among the given passages dropped", kept == [])

    # --- cache: keyed by org + question + index version
    iv = "test-index-v0"
    ans = {"route": "metadata_fact", "answer": "x", "citations": [], "retrieved": [], "not_found": False}
    ask.cache_put(ORG, "  What IS the Date? ", iv, ans)
    check("cache hit on normalised question", (ask.cache_get(ORG, "what is the date?", iv) or {}).get("answer") == "x")
    check("cache miss for another org", ask.cache_get("org_b", "what is the date?", iv) is None)
    check("cache miss for another index version", ask.cache_get(ORG, "what is the date?", "test-index-v1") is None)
    with conn() as c:
        c.execute("DELETE FROM answer_cache WHERE index_version=%s", (iv,))

    # --- "which documents mention X" goes to the exhaustive phrase list; titles need most words in common
    check("mention phrase from quotes", ask.mention_phrase('Which documents mention "monopoly"?', {"intent": "find"}) == "monopoly")
    check("no mention phrase for other finds", ask.mention_phrase("Which orders grant bail?", {"intent": "find"}) is None)
    check("short title does not match a longer named title",
          ask.strict_ratio("separation pay agreement", "agreement") < 85)
    stub_router({"scope": "many", "intent": "find", "entities": {}, "search_query": "x", "keywords": "makhana"})
    r = ask.ask('Which documents mention "makhana"?', ORG, use_cache=False)
    check("mention -> exhaustive list, no model call", r["route"] == "search" and r["cost_usd"] == 0.0 and r["retrieved"],
          (r["route"], r["cost_usd"]))
    check("mention citations all in the org", all(ask._owner_ok(ORG, c["doc_id"]) for c in r["citations"]))

    print(f"\n{'ALL PASSED' if not FAILS else f'{len(FAILS)} FAILED: {FAILS}'}")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
