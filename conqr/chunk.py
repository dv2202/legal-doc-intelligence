"""Structure-aware parent-child chunking over the canonical parsed JSON.

- Parents (about `index.parent_tokens`): runs of whole blocks; a heading starts a new parent once the
  current one is a quarter full, so sections stay together. Parents are stored, not embedded; the answer
  writer reads them.
- Children (about `index.child_tokens`): runs of whole blocks inside one parent. Children are embedded and
  searched. A block longer than a child is split at sentence ends with a small overlap; that is the only
  place overlap is used.
- Every child gets a context header (kind | document title | section) that is embedded with it, so a
  generic sentence ("the appeal is dismissed") still says which case it belongs to.
- Every chunk keeps org_id, doc_id, version, page range and character offsets into the parsed text, so a
  citation can be checked against the source.
Tokens are estimated as characters / 4.
"""
import re

from .config import cfg

SENT_END = re.compile(r"(?<=[.;:?!])\s+(?=[A-Z0-9(\"'“])")


def _tok(s: str) -> int:
    return len(s) // 4


def _split_long(block: dict, max_chars: int, overlap_chars: int) -> list[dict]:
    """Split one long block at sentence ends (hard cut if a sentence is itself too long), with overlap."""
    text, base = block["text"], block["start"]
    pieces, pos = [], 0
    bounds = [m.end() for m in SENT_END.finditer(text)] + [len(text)]
    while pos < len(text):
        limit = pos + max_chars
        cut = max((b for b in bounds if pos < b <= limit), default=min(limit, len(text)))
        pieces.append({**block, "text": text[pos:cut], "start": base + pos, "end": base + cut})
        if cut >= len(text):
            break
        pos = max(cut - overlap_chars, pos + 1)
        # move the overlap start to a word boundary
        sp = text.find(" ", pos)
        pos = sp + 1 if 0 <= sp < cut else pos
    return pieces


def chunk_doc(doc: dict, kind: str, title: str | None = None) -> tuple[list[dict], list[dict]]:
    """(parents, children) for one parsed document."""
    ic = cfg()["index"]
    child_chars = ic["child_tokens"] * 4
    parent_chars = ic["parent_tokens"] * 4
    overlap_chars = ic.get("overlap_tokens", 40) * 4
    blocks = [b for b in doc["blocks"] if b["text"].strip()]
    if not blocks:
        return [], []
    if not title:   # no extracted title: first two non-trivial lines (court + case number, act name + year ...)
        first = [b["text"] for b in blocks[:6] if len(b["text"].strip()) > 3][:2]
        title = " — ".join(" ".join(x.split())[:100] for x in first)
    title = " ".join(title.split())[:160]
    doc_id, org, version = doc["doc_id"], doc["org_id"], doc.get("version", 1)

    # 1) parents: whole blocks, new parent on a heading once a quarter full, or when full
    groups, cur, size, section = [], [], 0, ""
    for b in blocks:
        if b["type"] == "heading":
            if cur and size >= parent_chars // 4:
                groups.append((section, cur))
                cur, size = [], 0
            section = " ".join(b["text"].split())[:120]
        if cur and size + len(b["text"]) > parent_chars:
            groups.append((section, cur))
            cur, size = [], 0
        cur.append({**b, "section": section})
        size += len(b["text"]) + 1
    if cur:
        groups.append((section, cur))

    parents, children = [], []
    for pi, (_, pblocks) in enumerate(groups):
        pid = f"{doc_id}#p{pi}"
        parents.append({"parent_id": pid, "doc_id": doc_id, "org_id": org, "version": version, "kind": kind,
                        "title": title, "text": "\n".join(b["text"] for b in pblocks),
                        "page_start": pblocks[0]["page"], "page_end": pblocks[-1]["page"],
                        "start": pblocks[0]["start"], "end": pblocks[-1]["end"]})
        # 2) children: whole blocks up to child size; long blocks split with overlap
        units = []
        for b in pblocks:
            units += _split_long(b, child_chars, overlap_chars) if len(b["text"]) > child_chars else [b]
        cur = []
        for u in units + [None]:
            if u is not None and (not cur or sum(len(x["text"]) + 1 for x in cur) + len(u["text"]) <= child_chars):
                cur.append(u)
                continue
            if cur:
                sec = cur[0].get("section") or ""
                header = " | ".join(x for x in (kind, title, sec) if x)
                children.append({
                    "chunk_id": f"{doc_id}#c{len(children)}", "parent_id": pid, "doc_id": doc_id,
                    "org_id": org, "version": version, "kind": kind, "header": header,
                    "text": "\n".join(x["text"] for x in cur), "page": cur[0]["page"],
                    "page_end": cur[-1]["page"], "start": cur[0]["start"], "end": cur[-1]["end"]})
            cur = [u] if u is not None else []
    return parents, children


def embed_text(child: dict) -> str:
    return f"{child['header']}\n{child['text']}"
