"""Postgres access. Every query on document data takes org_id and filters on it in code."""
import contextlib
import threading

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .config import cfg, env

_pool: ConnectionPool | None = None
_pool_lock = threading.Lock()


def dsn() -> str:
    return env(cfg()["postgres"]["dsn_env"])


def pool() -> ConnectionPool:
    global _pool
    with _pool_lock:                       # one pool per process, even when threads race here
        if _pool is None:
            _pool = ConnectionPool(dsn(), min_size=1, max_size=16, kwargs={"row_factory": dict_row}, open=True)
    return _pool


@contextlib.contextmanager
def conn():
    """A pooled connection inside one transaction (commit on success, rollback on error)."""
    with pool().connection() as c:
        yield c


def connect() -> psycopg.Connection:
    """A standalone connection, for worker processes that must not share the parent pool."""
    return psycopg.connect(dsn(), row_factory=dict_row)
