"""Publisher metadata: fields the publisher embedded in the file itself, filled with no model call.

legislation.gov.uk CLML files carry a <ukm:Metadata> block (year, number, document type, dates).
The file path is never used here (paths are the eval's answer key). Cached on disk.
"""
import json
import threading

from lxml import etree

from . import source
from .config import data_root

DOC_TYPES = {
    "UnitedKingdomPublicGeneralAct": "UK Public General Act",
    "UnitedKingdomStatutoryInstrument": "UK Statutory Instrument",
    "ScottishStatutoryInstrument": "Scottish Statutory Instrument",
    "WelshStatutoryInstrument": "Welsh Statutory Instrument",
    "NorthernIrelandStatutoryRule": "Northern Ireland Statutory Rule",
    "ScottishAct": "Act of the Scottish Parliament",
    "EuropeanUnionRegulation": "EU Regulation",
    "EuropeanUnionDecision": "EU Decision",
    "EuropeanUnionDirective": "EU Directive",
}
_lock = threading.Lock()
_cache: dict | None = None


def _cache_path():
    p = data_root() / "cache" / "publisher.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _load():
    global _cache
    if _cache is None:
        p = _cache_path()
        _cache = json.loads(p.read_text()) if p.exists() else {}
    return _cache


def save():
    with _lock:
        _cache_path().write_text(json.dumps(_load()))


def clml_metadata(data: bytes) -> dict:
    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True, recover=True)
    root = etree.fromstring(data, parser)
    out = {}
    if root is None:
        return out
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        name = etree.QName(el.tag).localname
        val = el.get("Value")
        if name == "Year" and val and "year" not in out:
            out["year"] = val
        elif name == "Number" and val and val.isdigit() and "number" not in out:
            out["number"] = val
        elif name == "DocumentMainType" and val in DOC_TYPES:
            out["legislation_type"] = DOC_TYPES[val]
        elif name in ("EnactmentDate", "Made") and el.get("Date") and "enactment_date" not in out:
            out["enactment_date"] = el.get("Date")
    return out


def publisher_fields(doc_id: str, lane: str) -> dict:
    if lane != "xml" or not doc_id.startswith("raw/legislation/"):
        return {}
    c = _load()
    if doc_id in c:
        return c[doc_id]
    try:
        meta = clml_metadata(source.fetch(doc_id).data)
    except Exception:  # noqa: BLE001  no publisher metadata is not an error
        meta = {}
    with _lock:
        c[doc_id] = meta
    return meta
