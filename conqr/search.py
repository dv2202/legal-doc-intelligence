"""OpenSearch: index setup, bulk writes and org-filtered hybrid search (BM25 + HNSW, fused with RRF).

Children live in the versioned index (`opensearch.index`, e.g. docs-v1) behind the alias
(`opensearch.alias`, docs-live); queries always go through the alias, so a re-index can be switched
atomically. Parents live in `<index>-parents`. The org filter is added here, in code, on every query:
callers cannot leave it out and a model never builds a query.
"""
import os
import threading
from concurrent.futures import ThreadPoolExecutor

from opensearchpy import OpenSearch, helpers

from . import llm
from .config import cfg

_lock = threading.Lock()
_client = None


def client() -> OpenSearch:
    global _client
    with _lock:
        if _client is None:
            url = os.environ.get(cfg()["opensearch"]["url_env"], "http://localhost:9200")
            _client = OpenSearch(url, timeout=120, max_retries=3, retry_on_timeout=True)
    return _client


def names() -> tuple[str, str, str]:
    o = cfg()["opensearch"]
    return o["index"], o["alias"], o["index"] + "-parents"


# Main metadata fields copied onto every chunk of a file (scripts/enrich_chunks.py), so a search can
# filter or boost on them without a Postgres round trip. Keyword: exact values, as extracted.
META_FIELDS = ("title", "document_date", "jurisdiction", "issuing_body", "court", "case_number", "year")
META_PROPS = {f: {"type": "keyword", "ignore_above": 512} for f in META_FIELDS}

CHILD_MAPPING = {
    "settings": {"index": {"knn": True, "number_of_shards": 1, "number_of_replicas": 0,
                           "refresh_interval": "30s"}},
    "mappings": {"properties": {
        "chunk_id": {"type": "keyword"}, "parent_id": {"type": "keyword"}, "doc_id": {"type": "keyword"},
        "org_id": {"type": "keyword"}, "version": {"type": "integer"}, "kind": {"type": "keyword"},
        "header": {"type": "text", "analyzer": "english"},
        "text": {"type": "text", "analyzer": "english"},
        "page": {"type": "integer"}, "page_end": {"type": "integer"},
        "start": {"type": "integer"}, "end": {"type": "integer"},
        "has_vector": {"type": "boolean"},
        "meta": {"properties": META_PROPS},
        "vector": {"type": "knn_vector", "dimension": None,
                   "method": {"name": "hnsw", "engine": "lucene", "space_type": "cosinesimil",
                              "parameters": {"m": 16, "ef_construction": 128}}},
    }},
}
PARENT_MAPPING = {
    "settings": {"index": {"number_of_shards": 1, "number_of_replicas": 0, "refresh_interval": "30s"}},
    "mappings": {"properties": {
        "parent_id": {"type": "keyword"}, "doc_id": {"type": "keyword"}, "org_id": {"type": "keyword"},
        "version": {"type": "integer"}, "kind": {"type": "keyword"}, "title": {"type": "text"},
        "text": {"type": "text", "index": False},
        "page_start": {"type": "integer"}, "page_end": {"type": "integer"},
        "start": {"type": "integer"}, "end": {"type": "integer"}}},
}


def ensure_indexes() -> None:
    idx, alias, pidx = names()
    c = client()
    if not c.indices.exists(index=idx):
        m = CHILD_MAPPING
        m["mappings"]["properties"]["vector"]["dimension"] = cfg()["models"]["embedding_dims"]
        c.indices.create(index=idx, body=m)
    if not c.indices.exists(index=pidx):
        c.indices.create(index=pidx, body=PARENT_MAPPING)
    if not c.indices.exists_alias(name=alias):
        c.indices.put_alias(index=idx, name=alias)


def bulk(children: list[dict], parents: list[dict]) -> None:
    idx, _, pidx = names()
    acts = [{"_index": idx, "_id": ch["chunk_id"], "_source": ch} for ch in children]
    acts += [{"_index": pidx, "_id": p["parent_id"], "_source": p} for p in parents]
    helpers.bulk(client(), acts, chunk_size=500, request_timeout=180)


def delete_doc(doc_id: str) -> None:
    idx, _, pidx = names()
    for i in (idx, pidx):
        client().delete_by_query(index=i, body={"query": {"term": {"doc_id": doc_id}}}, refresh=True)


def _filters(org_id: str, doc_ids=None, kinds=None) -> list[dict]:
    if not org_id:
        raise ValueError("org_id is required on every search")
    f = [{"term": {"org_id": org_id}}]
    if doc_ids:
        f.append({"terms": {"doc_id": list(doc_ids)}})
    if kinds:
        f.append({"terms": {"kind": list(kinds)}})
    return f


SRC = ["chunk_id", "parent_id", "doc_id", "org_id", "kind", "header", "text", "page", "page_end", "start", "end"]


def bm25(org_id: str, query: str, k: int, doc_ids=None, kinds=None) -> list[dict]:
    _, alias, _ = names()
    body = {"size": k, "_source": SRC, "query": {"bool": {
        "filter": _filters(org_id, doc_ids, kinds),
        "must": [{"multi_match": {"query": query, "fields": ["text", "header^0.5"]}}]}}}
    return [h["_source"] | {"_score": h["_score"]} for h in client().search(index=alias, body=body)["hits"]["hits"]]


def knn(org_id: str, vector: list[float], k: int, doc_ids=None, kinds=None) -> list[dict]:
    _, alias, _ = names()
    body = {"size": k, "_source": SRC, "query": {"knn": {"vector": {
        "vector": vector, "k": k, "filter": {"bool": {"filter": _filters(org_id, doc_ids, kinds)}}}}}}
    return [h["_source"] | {"_score": h["_score"]} for h in client().search(index=alias, body=body)["hits"]["hits"]]


def hybrid(org_id: str, query: str, *, k: int | None = None, doc_ids=None, kinds=None,
           keywords: str | None = None, run_id=None) -> list[dict]:
    """BM25 (on `keywords` or the query) + vector search, both filtered to the org, fused with RRF.

    Returns child chunks ranked best first, each with `rrf` and the ranks it got from each list.
    """
    rc = cfg()["rag"]
    k = k or rc["rerank_top_n"]
    # BM25 runs while the query is embedded (the embedding call is the slow part)
    with ThreadPoolExecutor(2) as ex:
        f_lex = ex.submit(bm25, org_id, keywords or query, rc["bm25_k"], doc_ids, kinds)
        qv = llm.embed([query], task="RETRIEVAL_QUERY", stage="query_embed", run_id=run_id)[0]
        lex = f_lex.result()
    vec = knn(org_id, qv, rc["vector_k"], doc_ids, kinds)
    rrf_k = rc.get("rrf_k", 60)
    fused: dict[str, dict] = {}
    for name, hits in (("bm25", lex), ("vector", vec)):
        for rank, h in enumerate(hits, 1):
            e = fused.setdefault(h["chunk_id"], {**h, "rrf": 0.0, "ranks": {}})
            e["rrf"] += 1.0 / (rrf_k + rank)
            e["ranks"][name] = rank
    out = sorted(fused.values(), key=lambda x: -x["rrf"])[:k]
    for h in out:
        h.pop("_score", None)
        assert h["org_id"] == org_id            # defence in depth: never return another org's chunk
    return out


def phrase_docs(org_id: str, phrase: str, *, doc_ids=None, kinds=None, max_docs: int = 500,
                exact: bool = True) -> list[dict]:
    """Every file in the org whose text contains `phrase`, one chunk per file, best first.

    For "which documents mention X": the answer is every such file, so this is exhaustive, not top-k.
    The text field is stemmed ("supportability" -> "support"), so with exact=True each chunk must also contain
    the phrase as written (whole words, any case).
    """
    import re
    _, alias, _ = names()
    body = {"size": cfg()["rag"].get("mention_max_chunks", 2000), "_source": SRC,
            "query": {"bool": {"filter": _filters(org_id, doc_ids, kinds),
                               "must": [{"match_phrase": {"text": phrase}}]}}}
    pat = re.compile(r"(?<![\w])" + r"\s+".join(map(re.escape, phrase.split())) + r"(?![\w])", re.I)
    out, seen = [], set()
    for h in client().search(index=alias, body=body)["hits"]["hits"]:
        x = h["_source"]
        assert x["org_id"] == org_id
        if x["doc_id"] in seen or (exact and not pat.search(x["text"])):
            continue
        seen.add(x["doc_id"])
        out.append(x | {"_score": h["_score"]})
        if len(out) >= max_docs:
            break
    return out


def parents(org_id: str, parent_ids: list[str]) -> list[dict]:
    """Parent chunks by id, org-filtered."""
    if not parent_ids:
        return []
    _, _, pidx = names()
    body = {"size": len(parent_ids), "query": {"bool": {"filter": [
        {"term": {"org_id": org_id}}, {"terms": {"parent_id": list(parent_ids)}}]}}}
    hits = [h["_source"] for h in client().search(index=pidx, body=body)["hits"]["hits"]]
    order = {p: i for i, p in enumerate(parent_ids)}
    return sorted(hits, key=lambda h: order.get(h["parent_id"], 1e9))
