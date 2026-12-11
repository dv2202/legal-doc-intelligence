"""HTTP API for the prototype and its web UI.

The org comes from the X-Org-Id header here; in a real deployment the API gateway sets it from the user's SSO
session and the client cannot choose it. Every endpoint that returns documents filters by that org in code.

    uv run uvicorn api.app:app --port 8000
    curl -s localhost:8000/ask -H 'X-Org-Id: org_a' -H 'content-type: application/json' -d '{"question": "..."}'

Contract: docs/API.md. If web/dist exists (the built React app) it is served at "/".
"""
import sys
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from api import data                                      # noqa: E402
from conqr import ask as ask_mod                          # noqa: E402
from conqr import search                                  # noqa: E402

app = FastAPI(title="Conqr prototype")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])
ORGS = {"org_a", "org_b"}


def _org(x_org_id: str | None) -> str:
    if x_org_id not in ORGS:
        raise HTTPException(403, "unknown org")
    return x_org_id


class AskIn(BaseModel):
    question: str


@app.get("/health")
def health():
    try:
        n = search.client().count(index=search.names()[1])["count"]
        return {"ok": True, "indexed_chunks": n, "index_version": ask_mod.index_version()}
    except Exception as e:                                # noqa: BLE001
        return {"ok": False, "error": type(e).__name__}


@app.get("/orgs")
def orgs():
    return [o for o in data.orgs() if o["org_id"] in ORGS]


@app.post("/ask")
def ask(body: AskIn, x_org_id: str = Header(None)):
    org = _org(x_org_id)
    q = body.question.strip()
    if not q or len(q) > 2000:
        raise HTTPException(400, "question must be 1-2000 characters")
    res = ask_mod.ask(q, org, actor="api")
    return {k: res.get(k) for k in ("route", "answer", "citations", "not_found", "asked_user", "retrieved",
                                     "latency_ms", "cost_usd", "cache_hit", "plan", "filter", "trace", "error")}


@app.get("/docs/search")
def docs_search(q: str = "", limit: int = Query(20, ge=1, le=100), x_org_id: str = Header(None)):
    return data.search_docs(_org(x_org_id), q, limit)


@app.get("/doc/{doc_id:path}")
def doc(doc_id: str, x_org_id: str = Header(None)):
    d = data.doc_detail(_org(x_org_id), doc_id)
    if d is None:
        raise HTTPException(404, "no such document in this org")
    return d


@app.get("/schemas")
def schemas_():
    return data.schemas_view()


@app.get("/results")
def results():
    return data.results_view()


DIST = ROOT / "web" / "dist"
if DIST.exists():                                        # mounted last so API routes win
    app.mount("/", StaticFiles(directory=DIST, html=True), name="web")
