"""Canonical parsed JSON: pages, blocks with character offsets, boilerplate removed, and page checks."""
import collections
import json
import re
import unicodedata
from pathlib import Path

from .config import cfg, data_root

STOPWORDS = set("""the of and to in a is that for be by as on with or any this shall not are which
an it from such at under section was has been may other said if he his no its have all their than
order court act rule provided date made person where were also there within under against""".split())

STAMPS = [re.compile(p, re.I) for p in (
    r"^\s*web\s*copy\s*$", r"^\s*page\s+\d+\s*(of\s+\d+)?\s*$", r"^\s*-?\s*\d{1,4}\s*-?\s*$",
    r"^\s*uncontrolled copy\s*$", r"^\s*downloaded (on|from) .*$",
)]


def parsed_path(doc_id: str) -> Path:
    return data_root() / "parsed" / (doc_id.replace("/", "__") + ".json")


# ------------------------------------------------------------------ page checks

def _is_junk(ch: str) -> bool:
    if ch.isspace():
        return False
    cat = unicodedata.category(ch)
    return ch == "�" or cat in ("Co", "Cn", "Cc", "Cs") or (cat == "So" and ord(ch) > 0x2000)


def page_check(text: str) -> dict:
    """Measures used to decide if a page's text layer is good enough."""
    t = text.strip()
    n = len(t)
    junk = sum(_is_junk(c) for c in t) / n if n else 0.0
    # Tokens with no letter or digit (dot leaders, bullets, rules) say nothing about text quality.
    tokens = [x for x in re.findall(r"\S+", t) if any(unicodedata.category(ch)[0] in "LN" for ch in x)
              or any(_is_junk(ch) for ch in x) or not re.fullmatch(r"[.\-_=*·•…|—–]+", x)]
    real = stop = latin_tokens = 0
    for tok in tokens:
        w = tok.lower()
        cats = [unicodedata.category(ch)[0] for ch in w]
        # A real token is letters, marks and digits with ordinary punctuation (covers Devanagari,
        # table cells such as "0.11(acre)", hyphenated line breaks). Font-encoding garbage such as
        # "¼<½" fails here; ASCII-looking garbage ("vfHkizsr") is caught by the stopword test.
        if any(c in "LN" for c in cats) and all(c in "LMN" or ch in ".,;:()[]'\"-/%&$₹£€§" for c, ch in zip(cats, w)):
            real += 1
        core = w.strip(".,;:()[]'\"!?-")
        if core.isascii() and core.isalpha():
            latin_tokens += 1
            stop += core in STOPWORDS
    # Legacy Hindi font encodings (Kruti Dev etc.) put ; { | ` ] = inside ASCII "words": "fu;e", "x`g".
    odd = sum(bool(re.search(r"[A-Za-z][;{|`\]=~][A-Za-z]", x)) for x in tokens)
    odd_ratio = odd / len(tokens) if tokens else 0.0
    word_ratio = real / len(tokens) if tokens else 0.0
    stop_ratio = stop / latin_tokens if latin_tokens > 20 and latin_tokens > 0.5 * len(tokens) else None
    return {"chars": n, "junk_ratio": round(junk, 4), "word_ratio": round(word_ratio, 4),
            "stop_ratio": None if stop_ratio is None else round(stop_ratio, 4), "odd_ratio": round(odd_ratio, 4)}


def page_verdict(m: dict, image_cover: float) -> str | None:
    """None = page text is good. Otherwise the reason the page needs OCR.

    A short page with no large image is a genuinely short page (signature, blank), not a scan,
    so it is kept as is and not sent to paid OCR.
    """
    pc = cfg()["parse_checks"]
    if m["chars"] == 0:
        return "no_text" if image_cover >= pc["scan_image_cover"] else None
    if m["junk_ratio"] > pc["max_junk_ratio"]:
        return "junk"
    if m["chars"] >= 40 and m["word_ratio"] < pc["min_word_ratio"]:
        return "low_words"
    if (m["stop_ratio"] is not None and m["stop_ratio"] < pc["min_stopword_ratio"]
            and (m["word_ratio"] < pc["garbled_max_word_ratio"] or m["odd_ratio"] > pc["garbled_min_odd_ratio"])):
        return "garbled"
    if m["chars"] < pc["min_chars_per_page"] and image_cover >= pc["scan_image_cover"]:
        return "too_short"
    return None


# ------------------------------------------------------------------ boilerplate

def _shape(line: str) -> str:
    return re.sub(r"\d+", "#", line.strip().lower())


def strip_repeated(pages_lines: list[list[str]]) -> list[list[str]]:
    """Remove running headers/footers (same line shape at the top or bottom of many pages) and stamps."""
    if len(pages_lines) >= 3:
        edge = collections.Counter()
        for lines in pages_lines:
            cand = {_shape(l) for l in lines[:2] + lines[-2:] if l.strip()}
            edge.update(cand)
        thresh = max(3, int(0.5 * len(pages_lines)))
        repeated = {s for s, c in edge.items() if c >= thresh and len(s) < 120}
    else:
        repeated = set()
    out = []
    for lines in pages_lines:
        keep = []
        for i, l in enumerate(lines):
            at_edge = i < 2 or i >= len(lines) - 2
            if at_edge and _shape(l) in repeated:
                continue
            if any(p.match(l) for p in STAMPS):
                continue
            keep.append(l)
        out.append(keep)
    return out


# ------------------------------------------------------------------ blocks + document

def is_heading(text: str) -> bool:
    t = text.strip()
    if not t or len(t) > 90 or "\n" in t or t.endswith((".", ",", ";")):
        return False
    letters = [c for c in t if c.isalpha()]
    return bool(letters) and (sum(c.isupper() for c in letters) / len(letters) > 0.8
                              or re.match(r"^(part|chapter|schedule|section|article)\s+[\divx]+", t, re.I) is not None)


class DocBuilder:
    """Collects blocks and assigns ids and character offsets in the joined text."""

    def __init__(self):
        self.blocks: list[dict] = []
        self.pages: list[dict] = []
        self._pos = 0

    def add(self, text: str, page: int, btype: str | None = None):
        text = re.sub(r"[ \t]+", " ", text).strip()
        # Dot leaders and repealed-text placeholders (". . . . .") carry no content.
        text = re.sub(r"(?:\.\s?){4,}", " ", text).strip()
        if not text or not any(ch.isalnum() for ch in text):
            return
        btype = btype or ("heading" if is_heading(text) else "paragraph")
        start = self._pos
        end = start + len(text)
        self.blocks.append({"id": f"b{len(self.blocks) + 1}", "type": btype, "text": text,
                            "page": page, "start": start, "end": end})
        self._pos = end + 1                        # blocks are joined with "\n"

    def page(self, n: int, method: str = "text-layer", ocr_confidence=None, **extra):
        self.pages.append({"n": n, "method": method, "ocr_confidence": ocr_confidence, **extra})

    def text(self) -> str:
        return "\n".join(b["text"] for b in self.blocks)


def write_doc(doc_id: str, org_id: str, version: int, content_hash: str, b: DocBuilder,
              extra: dict | None = None) -> Path:
    doc = {"org_id": org_id, "doc_id": doc_id, "version": version, "content_hash": f"sha256:{content_hash}",
           "pipeline_version": cfg()["pipeline_version"], "pages": b.pages, "blocks": b.blocks}
    if extra:
        doc.update(extra)
    p = parsed_path(doc_id)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".part")
    tmp.write_text(json.dumps(doc, ensure_ascii=False))
    tmp.replace(p)
    return p
