"""Shared PostgreSQL connection pool.

Replaces the two SQLite files (backend/data/trades.db and ml_eval.db).
Both store modules (services/trade_store.py and services/ml_eval_store.py)
borrow connections from this one pool:

    with connection() as conn:
        conn.execute("SELECT ... WHERE id = %s", (trade_id,))

A borrowed connection runs one transaction: it COMMITs when the ``with``
block ends normally and ROLLs BACK if an exception escapes it.

Rows come back as dicts (``row["symbol"]``), the same way ``sqlite3.Row``
worked before, so the code that reads rows did not have to change.

The pool is opened in main.py's lifespan (so the backend fails fast with a
clear message if PostgreSQL is not reachable) and closed on shutdown. If a
store function is used before that (scripts, tests), it is opened lazily.
"""
from __future__ import annotations

import atexit
import logging
import threading
from contextlib import contextmanager
from typing import Iterator

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout

from .config import settings

logger = logging.getLogger("ss-neural.db")

_pool: ConnectionPool | None = None
_pool_lock = threading.Lock()
_atexit_registered = False

CONNECT_TIMEOUT_S = 10


class DatabaseNotConfigured(RuntimeError):
    pass


def _create_pool() -> ConnectionPool:
    if not settings.database_url:
        raise DatabaseNotConfigured(
            "DATABASE_URL is not set. Create backend/.env from backend/.env.example "
            "with: DATABASE_URL=postgresql://<user>:<password>@localhost:5432/<database>"
        )
    return ConnectionPool(
        settings.database_url,
        min_size=1,
        max_size=5,                       # plenty for one backend process
        kwargs={"row_factory": dict_row, "connect_timeout": CONNECT_TIMEOUT_S},
        timeout=CONNECT_TIMEOUT_S,        # max wait to borrow a connection
        open=False,
        name="ss-neural",
    )


def _check_connection() -> None:
    """One direct connection first, so a failure reports the real reason
    (wrong password, unknown database, server not running) instead of the
    pool's generic timeout."""
    try:
        psycopg.connect(settings.database_url, connect_timeout=CONNECT_TIMEOUT_S).close()
    except psycopg.OperationalError as exc:
        reason = str(exc).strip().splitlines()[-1] if str(exc).strip() else repr(exc)
        raise RuntimeError(
            f"Could not connect to PostgreSQL: {reason}\n"
            "Check that the PostgreSQL server is running and that DATABASE_URL in "
            "backend/.env has the right user, password and database name."
        ) from None


def open_pool() -> None:
    """Open the pool and check PostgreSQL is reachable (called at startup)."""
    global _pool, _atexit_registered
    with _pool_lock:
        if _pool is not None and not _pool.closed:
            return
        _pool = _create_pool()
        _check_connection()
        try:
            _pool.open(wait=True, timeout=CONNECT_TIMEOUT_S)
        except PoolTimeout as exc:
            raise RuntimeError(
                "Connected to PostgreSQL once, but the connection pool could not "
                "fill in time. Check the database server's load and connection limit."
            ) from exc
        if not _atexit_registered:
            # Stops the pool's worker threads when Python exits, also for
            # scripts that never call close_pool().
            atexit.register(close_pool)
            _atexit_registered = True
    logger.info("Connected to PostgreSQL")


def close_pool() -> None:
    global _pool
    with _pool_lock:
        if _pool is not None:
            _pool.close()
            _pool = None


@contextmanager
def connection() -> Iterator[psycopg.Connection]:
    """Borrow a connection; one transaction per ``with`` block."""
    if _pool is None or _pool.closed:
        open_pool()
    assert _pool is not None
    with _pool.connection() as conn:
        yield conn
