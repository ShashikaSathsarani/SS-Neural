"""Persistent trade store backed by SQLite.

Stores every trade the paper-trading bot opens, tracks its lifecycle
(OPEN → TARGET | STOP | TIMEOUT), and keeps closed trades forever so
the /analytics page can show an accumulating history instead of just
the rolling 600-candle backtest window.

SQLite is built into Python (no extra dependency), handles concurrent
reads safely, and is more than enough for a single-user dashboard.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from dataclasses import dataclass
from typing import Any

# Database lives in backend/data/ (gitignored)
_DB_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "data")
_DB_PATH = os.path.join(_DB_DIR, "trades.db")

_lock = threading.Lock()


def _ensure_dir():
    os.makedirs(_DB_DIR, exist_ok=True)


def _connect() -> sqlite3.Connection:
    _ensure_dir()
    conn = sqlite3.connect(_DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db():
    """Create tables if they don't exist. Called once on startup."""
    with _lock, _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS trades (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol        TEXT NOT NULL,
                direction     TEXT NOT NULL,
                entry_price   REAL NOT NULL,
                stop          REAL NOT NULL,
                target        REAL NOT NULL,
                confidence    REAL NOT NULL,
                atr           REAL,
                rsi           REAL,
                ema_fast      REAL,
                ema_slow      REAL,
                entry_time    REAL NOT NULL,   -- unix seconds
                status        TEXT NOT NULL DEFAULT 'OPEN',  -- OPEN|TARGET|STOP|TIMEOUT
                exit_price    REAL,
                exit_time     REAL,
                r_multiple    REAL,
                pnl_pct       REAL,
                interval      TEXT DEFAULT '1h',
                created_at    REAL NOT NULL,
                updated_at    REAL NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_trades_status ON trades(status)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_trades_symbol ON trades(symbol)"
        )
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_trades_symbol_entry ON trades(symbol, entry_time)"
        )
        conn.commit()


@dataclass
class Trade:
    id: int | None
    symbol: str
    direction: str
    entry_price: float
    stop: float
    target: float
    confidence: float
    atr: float | None
    rsi: float | None
    ema_fast: float | None
    ema_slow: float | None
    entry_time: float
    status: str  # OPEN | TARGET | STOP | TIMEOUT
    exit_price: float | None
    exit_time: float | None
    r_multiple: float | None
    pnl_pct: float | None
    interval: str
    created_at: float
    updated_at: float

    def to_dict(self) -> dict:
        """JSON-serialisable dict matching the frontend's BacktestTrade shape."""
        return {
            "signal": {
                "time": self.entry_time,
                "symbol": self.symbol,
                "direction": self.direction,
                "entry": self.entry_price,
                "stop": self.stop,
                "target": self.target,
                "confidence": self.confidence,
                "atr": self.atr or 0,
                "rsi": self.rsi or 0,
                "emaFast": self.ema_fast or 0,
                "emaSlow": self.ema_slow or 0,
            },
            "status": self.status,
            "exitTime": self.exit_time or self.entry_time,
            "exitPrice": self.exit_price or self.entry_price,
            "outcome": "target" if self.status == "TARGET" else "stop" if self.status == "STOP" else "timeout",
            "pnlPct": self.pnl_pct or 0,
            "rMultiple": self.r_multiple or 0,
        }


def _row_to_trade(row: sqlite3.Row) -> Trade:
    return Trade(
        id=row["id"],
        symbol=row["symbol"],
        direction=row["direction"],
        entry_price=row["entry_price"],
        stop=row["stop"],
        target=row["target"],
        confidence=row["confidence"],
        atr=row["atr"],
        rsi=row["rsi"],
        ema_fast=row["ema_fast"],
        ema_slow=row["ema_slow"],
        entry_time=row["entry_time"],
        status=row["status"],
        exit_price=row["exit_price"],
        exit_time=row["exit_time"],
        r_multiple=row["r_multiple"],
        pnl_pct=row["pnl_pct"],
        interval=row["interval"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def open_trade(signal: dict, interval: str = "1h") -> Trade | None:
    """Open a new trade from a signal dict. Returns None if a trade for
    this symbol+entry_time already exists (deduplication)."""
    now = time.time()
    trade = Trade(
        id=None,
        symbol=signal["symbol"],
        direction=signal["direction"],
        entry_price=signal["entry"],
        stop=signal["stop"],
        target=signal["target"],
        confidence=signal["confidence"],
        atr=signal.get("atr"),
        rsi=signal.get("rsi"),
        ema_fast=signal.get("emaFast"),
        ema_slow=signal.get("emaSlow"),
        entry_time=signal["time"],
        status="OPEN",
        exit_price=None,
        exit_time=None,
        r_multiple=None,
        pnl_pct=None,
        interval=interval,
        created_at=now,
        updated_at=now,
    )
    with _lock, _connect() as conn:
        try:
            conn.execute(
                """
                INSERT INTO trades (symbol, direction, entry_price, stop, target,
                    confidence, atr, rsi, ema_fast, ema_slow, entry_time, status,
                    interval, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (trade.symbol, trade.direction, trade.entry_price, trade.stop,
                 trade.target, trade.confidence, trade.atr, trade.rsi,
                 trade.ema_fast, trade.ema_slow, trade.entry_time, trade.status,
                 trade.interval, trade.created_at, trade.updated_at),
            )
            conn.commit()
            trade.id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            return trade
        except sqlite3.IntegrityError:
            # Duplicate (symbol, entry_time) — already tracked
            return None


def close_trade(trade_id: int, status: str, exit_price: float, exit_time: float):
    """Close a trade and compute R-multiple + pnl."""
    with _lock, _connect() as conn:
        row = conn.execute("SELECT * FROM trades WHERE id = ?", (trade_id,)).fetchone()
        if not row:
            return None
        trade = _row_to_trade(row)
        risk = abs(trade.entry_price - trade.stop)
        if trade.direction == "BUY":
            pnl = exit_price - trade.entry_price
        else:
            pnl = trade.entry_price - exit_price
        r_mult = (pnl / risk) if risk > 0 else 0
        pnl_pct = ((pnl / trade.entry_price) * 100) if trade.entry_price > 0 else 0
        now = time.time()
        conn.execute(
            """
            UPDATE trades SET status=?, exit_price=?, exit_time=?, r_multiple=?,
                pnl_pct=?, updated_at=? WHERE id=?
            """,
            (status, exit_price, exit_time, r_mult, pnl_pct, now, trade_id),
        )
        conn.commit()
        trade.status = status
        trade.exit_price = exit_price
        trade.exit_time = exit_time
        trade.r_multiple = r_mult
        trade.pnl_pct = pnl_pct
        trade.updated_at = now
        return trade


def get_open_trades() -> list[Trade]:
    with _lock, _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM trades WHERE status='OPEN' ORDER BY entry_time DESC"
        ).fetchall()
        return [_row_to_trade(r) for r in rows]


def get_closed_trades(limit: int = 200) -> list[Trade]:
    with _lock, _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM trades WHERE status IN ('TARGET','STOP','TIMEOUT') "
            "ORDER BY exit_time DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [_row_to_trade(r) for r in rows]


def get_all_trades(limit: int = 500) -> list[Trade]:
    with _lock, _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM trades ORDER BY entry_time DESC LIMIT ?", (limit,)
        ).fetchall()
        return [_row_to_trade(r) for r in rows]


def get_trades_for_symbol(symbol: str, limit: int = 200) -> list[Trade]:
    with _lock, _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM trades WHERE symbol=? ORDER BY entry_time DESC LIMIT ?",
            (symbol, limit),
        ).fetchall()
        return [_row_to_trade(r) for r in rows]
