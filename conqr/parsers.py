"""Stage 1 steps 3-5: repair and parser lanes. Each lane fills a DocBuilder and lists pages that need OCR.

Lanes: pdf (PyMuPDF text layer, per-page test), html (EDGAR, UKSC), xml (CLML legislation),
json (swarb field map), zip (govinfo packages), metadata (manifests, case pages -> Postgres).
No macros or scripts are ever executed; XML is parsed without network or entity expansion.
"""
import io
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf as fitz
import pikepdf
from bs4 import BeautifulSoup
from lxml import etree

from .intake import safe_unzip, sniff
from .normalise import DocBuilder, page_check, page_verdict, strip_repeated

fitz.TOOLS.mupdf_display_errors(False)
fitz.TOOLS.mupdf_display_warnings(False)


class ParseError(Exception):
    """Permanent: the file cannot be parsed."""


@dataclass
class OcrPage:
    page_no: int
    reason: str
    metrics: dict


@dataclass
class ParseOut:
    builder: DocBuilder = field(default_factory=DocBuilder)
    ocr: list[OcrPage] = field(default_factory=list)
    n_pages: int = 0
    notes: list[str] = field(default_factory=list)
    companion: dict | None = None             # metadata lane output


# ------------------------------------------------------------------ PDF

def open_pdf(data: bytes | None = None, path: Path | None = None) -> tuple[fitz.Document, str | None]:
    """Open a PDF; rebuild with pikepdf if PyMuPDF cannot; unlock empty passwords."""
    note = None
    try:
        doc = fitz.open(path) if path else fitz.open(stream=data, filetype="pdf")
        if doc.page_count == 0:
            raise RuntimeError("no pages")
    except Exception:
        try:
            src = pikepdf.open(path if path else io.BytesIO(data), password="")
            buf = io.BytesIO()
            src.save(buf)
            doc = fitz.open(stream=buf.getvalue(), filetype="pdf")
            note = "repaired"
        except Exception as e:
            raise ParseError(f"unreadable pdf: {type(e).__name__}") from e
    if doc.needs_pass and not doc.authenticate(""):
        raise ParseError("encrypted pdf")
    return doc, note


def image_cover(page: fitz.Page) -> float:
    area = page.rect.width * page.rect.height or 1
    cover = 0.0
    try:
        for im in page.get_image_info():
            x0, y0, x1, y1 = im["bbox"]
            cover += max(0, x1 - x0) * max(0, y1 - y0)
    except Exception:
        return 0.0
    return min(1.0, cover / area)


def parse_pdf(out: ParseOut, data: bytes | None = None, path: Path | None = None, page_offset: int = 0):
    doc, note = open_pdf(data, path)
    if note:
        out.notes.append(note)
    page_blocks: list[list[str]] = []
    bad: dict[int, OcrPage] = {}
    for i, page in enumerate(doc):
        n = page_offset + i + 1
        try:
            blocks = [b[4] for b in page.get_text("blocks", sort=True) if b[6] == 0]
        except Exception:
            blocks = []
        text = "\n".join(blocks)
        m = page_check(text)
        verdict = page_verdict(m, image_cover(page))
        if verdict:
            bad[n] = OcrPage(n, verdict, m)
            blocks = []                                   # garbled text is not indexed
        page_blocks.append(blocks)
    page_blocks = strip_repeated(page_blocks)
    for i, blocks in enumerate(page_blocks):
        n = page_offset + i + 1
        out.builder.page(n, "ocr-pending" if n in bad else "text-layer")
        for b in blocks:
            out.builder.add(b, n)
    out.ocr.extend(bad.values())
    out.n_pages += doc.page_count
    doc.close()


# ------------------------------------------------------------------ HTML

DROP_TAGS = ["script", "style", "noscript", "nav", "header", "footer", "form", "button", "svg", "iframe",
             "object", "embed", "template", "link", "meta"]
BLOCK_TAGS = ["h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "table", "pre", "blockquote", "dt", "dd"]


def html_blocks(html: bytes | str) -> list[tuple[str, str]]:
    """(type, text) blocks from HTML. Uses <article>/<main> when present (UKSC pages)."""
    soup = BeautifulSoup(html, "lxml")
    for t in soup(DROP_TAGS):
        t.decompose()
    root = soup.find("article") or soup.find("main") or soup.body or soup
    out: list[tuple[str, str]] = []
    covered = 0
    for el in root.find_all(BLOCK_TAGS):
        if el.find_parent(BLOCK_TAGS):
            continue
        if el.name == "table":
            rows = []
            for tr in el.find_all("tr"):
                cells = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
                cells = [c for c in cells if c]
                if cells:
                    rows.append(" | ".join(cells))
            text = "\n".join(rows)
            btype = "table"
        else:
            text = el.get_text(" ", strip=True)
            btype = "heading" if el.name[0] == "h" else ("list" if el.name == "li" else None)
        if text:
            out.append((btype, text))
            covered += len(text)
    full = root.get_text("\n", strip=True)
    if covered < 0.5 * len(full):
        # div-only HTML (common in EDGAR): fall back to line-based paragraphs
        out = [(None, line) for line in full.split("\n") if line.strip()]
    return out


def parse_html(out: ParseOut, data: bytes):
    for btype, text in html_blocks(data):
        out.builder.add(text, 1, btype)
    out.builder.page(1)
    out.n_pages += 1


# ------------------------------------------------------------------ XML (CLML legislation)

XML_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True, recover=True)
CLML_SKIP = {"Metadata", "Contents", "Commentaries", "CommentaryRef", "MarginNote", "Resources"}
CLML_LEAF = {"Title", "LongTitle", "Number", "Text", "Subtitle", "Footnote", "IntroductoryText",
             "SignedSection", "Para", "DateOfEnactment", "PrimaryPrelims", "SecondaryPrelims"}
CLML_HEAD = {"Title", "Number", "Subtitle"}
CLML_RECURSE = {"Para", "PrimaryPrelims", "SecondaryPrelims", "SignedSection", "IntroductoryText"}


def _local(tag) -> str:
    return etree.QName(tag).localname if isinstance(tag, str) else ""


def clml_blocks(data: bytes) -> list[tuple[str, str]]:
    root = etree.fromstring(data, XML_PARSER)
    if root is None:
        raise ParseError("empty xml")
    out: list[tuple[str, str]] = []
    pending = [""]

    def text_of(el) -> str:
        return re.sub(r"\s+", " ", " ".join(t for t in el.itertext())).strip()

    def walk(el):
        name = _local(el.tag)
        if name in CLML_SKIP:
            return
        if name == "Pnumber":
            pending[0] = text_of(el)
            return
        if name == "tr":
            cells = [text_of(c) for c in el if _local(c.tag) in ("td", "th")]
            if any(cells):
                out.append(("table", " | ".join(c for c in cells if c)))
            return
        if name in CLML_LEAF and not (name in CLML_RECURSE and any(_local(c.tag) in CLML_LEAF for c in el)):
            t = text_of(el)
            if t:
                if pending[0]:
                    t = f"{pending[0]} {t}"
                    pending[0] = ""
                out.append(("heading" if name in CLML_HEAD else None, t))
            return
        for child in el:
            walk(child)

    walk(root)
    if not out:                                    # unknown XML vocabulary: plain text fallback
        out = [(None, line) for line in etree.tostring(root, method="text", encoding="unicode").split("\n")
               if line.strip()]
    return out


def parse_xml(out: ParseOut, data: bytes):
    for btype, text in clml_blocks(data):
        out.builder.add(text, 1, btype)
    out.builder.page(1)
    out.n_pages += 1


# ------------------------------------------------------------------ JSON (swarb field map)

def parse_json(out: ParseOut, data: bytes):
    try:
        d = json.loads(data)
    except json.JSONDecodeError as e:
        raise ParseError(f"bad json: {e.msg}") from e

    def rendered(v):
        return v.get("rendered", "") if isinstance(v, dict) else (v or "")

    if isinstance(d, dict) and "content" in d:
        title = BeautifulSoup(rendered(d.get("title")), "lxml").get_text(" ", strip=True)
        if title:
            out.builder.add(title, 1, "heading")
        if d.get("date"):
            out.builder.add(f"Date: {d['date'][:10]}", 1)
        for btype, text in html_blocks(rendered(d.get("content")) or "<p></p>"):
            out.builder.add(text, 1, btype)
    else:                                          # generic JSON: every string value is a paragraph
        def strings(v):
            if isinstance(v, str):
                yield v
            elif isinstance(v, dict):
                for x in v.values():
                    yield from strings(x)
            elif isinstance(v, list):
                for x in v:
                    yield from strings(x)
        for s in strings(d):
            out.builder.add(s, 1)
    out.builder.page(1)
    out.n_pages += 1


# ------------------------------------------------------------------ ZIP (govinfo packages)

def parse_zip(out: ParseOut, data: bytes):
    members = safe_unzip(data)
    meta = {}
    for m in sorted(members, key=lambda m: m.name):
        kind = sniff(m.data[:2048])
        base = m.name.rsplit("/", 1)[-1]
        if kind == "pdf":
            parse_pdf(out, data=m.data, page_offset=out.n_pages)
        elif kind == "xml" and base in ("mods.xml",):
            meta["mods"] = xml_fields(m.data)
        elif kind == "xml" and base in ("dip.xml", "premis.xml"):
            continue                               # packaging metadata
        elif kind == "html":
            parse_html(out, m.data)
        elif kind == "xml":
            parse_xml(out, m.data)
    out.notes.append(f"zip:{len(members)} members")
    if meta:
        out.companion = meta


# ------------------------------------------------------------------ metadata companions

def xml_fields(data: bytes, limit: int = 200) -> dict:
    """Leaf element texts and attributes of a metadata XML, keyed by local name."""
    root = etree.fromstring(data, XML_PARSER)
    fields: dict[str, list] = {}
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        name = _local(el.tag)
        txt = (el.text or "").strip()
        if len(el) == 0 and txt:
            fields.setdefault(name, []).append(txt[:500])
        for k, v in el.attrib.items():
            if len(fields) < limit and _local(k) in ("DocumentMainType", "Year", "Number", "Value", "Date",
                                                      "RestrictStartDate", "href", "title", "type"):
                fields.setdefault(f"{name}@{_local(k)}", []).append(v[:300])
    return {k: (v[0] if len(v) == 1 else v[:20]) for k, v in list(fields.items())[:limit]}


def parse_companion(out: ParseOut, data: bytes, real_type: str):
    if real_type == "xml":
        out.companion = {"type": "manifest", "fields": xml_fields(data)}
    elif real_type == "html":
        soup = BeautifulSoup(data, "lxml")
        for t in soup(DROP_TAGS):
            t.decompose()
        root = soup.find("article") or soup.find("main") or soup.body or soup
        pairs = {}
        for dt in root.find_all("dt"):
            dd = dt.find_next_sibling("dd")
            if dd:
                pairs[dt.get_text(" ", strip=True)] = dd.get_text(" ", strip=True)
        title = soup.title.get_text(strip=True) if soup.title else ""
        out.companion = {"type": "case-page", "title": title, "fields": pairs,
                         "text": root.get_text(" ", strip=True)[:20000]}
    else:
        raise ParseError(f"companion of type {real_type}")


# ------------------------------------------------------------------ dispatch

def parse_file(path: Path, lane: str, real_type: str) -> ParseOut:
    out = ParseOut()
    if lane == "pdf":
        parse_pdf(out, path=path)
        return out
    data = path.read_bytes()
    if lane == "metadata":
        parse_companion(out, data, real_type)
    elif lane == "html":
        parse_html(out, data)
    elif lane == "xml":
        parse_xml(out, data)
    elif lane == "json":
        parse_json(out, data)
    elif lane == "zip":
        parse_zip(out, data)
    else:
        raise ParseError(f"no lane for type {real_type}")
    return out
