"""Read files from S3 through the presigned URLs (S3 read in place, no bulk copy).

The URL file is a secret: URLs are never printed, logged or written to errors.
Bytes are verified against the indexed size; a mismatch is re-downloaded.
A raw copy is kept under $DATA_ROOT/raw_cache only when asked (e.g. files that
need OCR later, since the links expire).
"""
import csv
import functools
import hashlib
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

from .config import cfg, data_root, path


class TemporaryError(Exception):
    """Worth retrying later (network, 5xx, size mismatch)."""


class PermanentError(Exception):
    """Retrying will not help (expired link, 404, no URL)."""


@dataclass
class Fetched:
    key: str
    data: bytes
    sha256: str
    from_cache: bool


@functools.lru_cache(maxsize=1)
def _urls() -> dict[str, tuple[str, int]]:
    out = {}
    with open(path("presigned_urls"), newline="") as f:
        for r in csv.DictReader(f):
            out[r["key"]] = (r["url"], int(r["size_bytes"]))
    return out


def has_url(key: str) -> bool:
    return key in _urls()


def cache_path(key: str) -> Path:
    return data_root() / "raw_cache" / key


def _client() -> httpx.Client:
    return httpx.Client(timeout=cfg()["source"]["timeout_s"], follow_redirects=True)


_thread_client: httpx.Client | None = None


def _get_client() -> httpx.Client:
    global _thread_client
    if _thread_client is None:
        _thread_client = _client()
    return _thread_client


def fetch(key: str, keep_copy: bool = False) -> Fetched:
    """Return the file's bytes. Reads the local cache first if a verified copy exists."""
    if key not in _urls():
        raise PermanentError("no URL for key")
    url, size = _urls()[key]

    cp = cache_path(key)
    if cp.exists() and cp.stat().st_size == size:
        data = cp.read_bytes()
        return Fetched(key, data, hashlib.sha256(data).hexdigest(), True)

    src = cfg()["source"]
    last = "unknown"
    for attempt in range(src["retries"]):
        try:
            r = _get_client().get(url)
            if r.status_code in (403, 404):
                # 403 on a presigned URL is an expired or bad signature: permanent.
                raise PermanentError(f"http {r.status_code}")
            if r.status_code >= 400:
                raise TemporaryError(f"http {r.status_code}")
            data = r.content
            if len(data) != size:
                raise TemporaryError(f"size {len(data)} != {size}")
            if keep_copy:
                save_copy(key, data)
            return Fetched(key, data, hashlib.sha256(data).hexdigest(), False)
        except PermanentError:
            raise
        except (TemporaryError, httpx.HTTPError) as e:
            # str(e) of an httpx error can include the URL: keep only the type and status text.
            last = e.args[0] if isinstance(e, TemporaryError) else type(e).__name__
            time.sleep(src["backoff_base_s"] ** attempt)
    raise TemporaryError(last)


def save_copy(key: str, data: bytes) -> Path:
    cp = cache_path(key)
    cp.parent.mkdir(parents=True, exist_ok=True)
    tmp = cp.with_name(cp.name + ".part")
    tmp.write_bytes(data)
    tmp.replace(cp)
    return cp
