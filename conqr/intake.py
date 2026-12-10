"""Stage 1 steps 1-2: intake (idempotency, real type, safe unzip) and family + primary choice."""
import hashlib
import io
import zipfile
from dataclasses import dataclass

from .config import cfg

# ------------------------------------------------------------------ idempotency


def idem_key(org_id: str, sha256: str, pipeline_version: str) -> str:
    return hashlib.sha256(f"{org_id}|{sha256}|{pipeline_version}".encode()).hexdigest()


# ------------------------------------------------------------------ real type from bytes

def sniff(head: bytes) -> str:
    """Real file type from the first bytes, ignoring the extension."""
    h = head.lstrip(b"\xef\xbb\xbf \t\r\n")
    if h.startswith(b"%PDF") or b"%PDF-" in head[:1024]:
        return "pdf"
    if h.startswith(b"PK\x03\x04") or h.startswith(b"PK\x05\x06"):
        return "zip"
    if h[:1] in (b"{", b"["):
        return "json"
    low = h[:512].lower()
    if low.startswith(b"<!doctype html") or low.startswith(b"<html") or b"<html" in low:
        return "html"
    if low.startswith(b"<?xml") or low.startswith(b"<"):
        # XML that is really XHTML stays html
        return "html" if b"<html" in head[:4096].lower() else "xml"
    if h.startswith(b"\xd0\xcf\x11\xe0"):
        return "ole"          # legacy Office (doc/xls)
    sample = head[:4096]
    if sample and sum(b < 9 or 13 < b < 32 for b in sample) / len(sample) < 0.01:
        return "text"
    return "unknown"


LANE_BY_TYPE = {"pdf": "pdf", "html": "html", "xml": "xml", "json": "json", "zip": "zip"}


TEXT_TYPES = {"html", "xml", "json", "text"}
EXT_LANE = {"htm": "html", "html": "html", "xml": "xml", "json": "json"}


def lane_for(real_type: str, role: str, ext: str = "") -> str:
    """Lane from the real type. Binary types always win over the extension; among text types the
    extension decides (old EDGAR .htm files are plain text or SGML, which the HTML lane reads)."""
    if role == "metadata-companion":
        return "metadata"
    if real_type in TEXT_TYPES and ext in EXT_LANE:
        return EXT_LANE[ext]
    if real_type == "text":
        return "html"
    return LANE_BY_TYPE.get(real_type, "other")


# ------------------------------------------------------------------ safe unzip

class UnsafeArchive(Exception):
    pass


@dataclass
class Member:
    name: str
    data: bytes


def safe_unzip(data: bytes, depth: int = 0) -> list[Member]:
    """Unzip with size, count and depth limits. Nested zips are expanded up to zip_max_depth."""
    lim = cfg()["intake"]
    if depth > lim["zip_max_depth"]:
        raise UnsafeArchive("zip nested too deep")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise UnsafeArchive(f"bad zip: {e}") from e
    infos = [i for i in z.infolist() if not i.is_dir()]
    if len(infos) > lim["zip_max_files"]:
        raise UnsafeArchive(f"zip has {len(infos)} files")
    declared = sum(i.file_size for i in infos)
    if declared > lim["zip_max_total_mb"] * 2**20:
        raise UnsafeArchive(f"zip expands to {declared / 2**20:.0f} MB")
    out, total = [], 0
    for i in infos:
        if i.filename.startswith("/") or ".." in i.filename.split("/"):
            raise UnsafeArchive("zip path escapes archive")
        if i.compress_size and i.file_size / i.compress_size > 200:
            raise UnsafeArchive("zip compression ratio too high")
        with z.open(i) as f:
            b = f.read(lim["zip_max_total_mb"] * 2**20 - total + 1)
        total += len(b)
        if total > lim["zip_max_total_mb"] * 2**20:
            raise UnsafeArchive("zip expands past the size limit")
        if sniff(b[:2048]) == "zip":
            out += [Member(f"{i.filename}/{m.name}", m.data) for m in safe_unzip(b, depth + 1)]
        else:
            out.append(Member(i.filename, b))
    return out


# ------------------------------------------------------------------ family + primary

LEGISLATION_ORDER = ["revised", "original", "document-pdf", "print-version"]


def primary_flags(files: list[dict]) -> dict[str, bool]:
    """Pick the one file per family parsed as the main text.

    files: dicts with key, source, role, rendition, ext.
    Legislation: revised XML > original XML > PDFs. UKSC: HTML judgment, PDF is its twin.
    govinfo: a non-zip rendition if one exists. Other sources: one-file families.
    """
    src = files[0]["source"]
    flags = {f["key"]: False for f in files}
    docs = [f for f in files if f["role"] in ("document", "alternate-rendition")]
    if not docs:
        return flags                                   # manifest-only family
    if src == "legislation":
        ranked = sorted(docs, key=lambda f: LEGISLATION_ORDER.index(f["rendition"])
                        if f["rendition"] in LEGISLATION_ORDER else 9)
        flags[ranked[0]["key"]] = True
    elif src == "uksc":
        html = [f for f in docs if "html" in f["rendition"]]
        flags[(html or docs)[0]["key"]] = True
    elif src == "govinfo":
        non_zip = [f for f in docs if f["ext"] != "zip"]
        flags[(non_zip or docs)[0]["key"]] = True
    else:
        for f in docs:
            flags[f["key"]] = True
    return flags
