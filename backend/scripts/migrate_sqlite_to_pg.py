"""One-off: copy existing SQLite data into PostgreSQL.

Copies
    backend/data/trades.db   : trades          -> trades
    backend/data/ml_eval.db  : predictions     -> ml_predictions
                               daily_summary   -> ml_daily_summary
                               meta            -> ml_meta

Run it once, from the backend folder, with the backend's venv Python and
DATABASE_URL set in backend/.env:

    python scripts\\migrate_sqlite_to_pg.py

* Safe to re-run: rows that are already in PostgreSQL are skipped.
* Trade ids are kept, then the id counter is moved past the highest id so
  new trades don't collide with migrated ones.
* The SQLite files are NOT changed or deleted. Keep them as a backup until
  you're happy with PostgreSQL.
* At the end it prints SQLite vs PostgreSQL row counts so you can check
  nothing was lost.
"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from psycopg.types.json import Jsonb  # noqa: E402

from app.db import close_pool, connection, open_pool  # noqa: E402
from app.services import ml_eval_store, trade_store  # noqa: E402

DATA = BACKEND / "data"
TRADES_DB = DATA / "trades.db"
ML_DB = DATA / "ml_eval.db"

TRADE_COLS = [
    "id", "symbol", "direction", "entry_price", "stop", "target", "confidence",
    "atr", "rsi", "ema_fast", "ema_slow", "entry_time", "status", "exit_price",
    "exit_time", "r_multiple", "pnl_pct", "interval", "created_at", "updated_at",
]
PRED_COLS = [
    "candle_time", "close_price", "prob_up", "prediction", "signal", "regime",
    "conf_threshold", "model_trained_on", "logged_at", "status", "next_close",
    "actual", "correct", "resolved_at",
]


def _sqlite_rows(path: Path, table: str) -> list[sqlite3.Row]:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)  # read-only
    conn.row_factory = sqlite3.Row
    try:
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        return conn.execute(f"SELECT * FROM {table}").fetchall() if exists else []
    finally:
        conn.close()


def _count(table: str) -> int:
    with connection() as conn:
        return conn.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()["c"]


def migrate_trades() -> tuple[int, int]:
    if not TRADES_DB.exists():
        print(f"  {TRADES_DB.name}: not found, skipped")
        return 0, 0
    rows = _sqlite_rows(TRADES_DB, "trades")
    placeholders = ", ".join(["%s"] * len(TRADE_COLS))
    inserted = 0
    with connection() as conn:
        for r in rows:
            cur = conn.execute(
                f"INSERT INTO trades ({', '.join(TRADE_COLS)}) VALUES ({placeholders}) "
                "ON CONFLICT DO NOTHING",  # same id or same (symbol, entry_time)
                tuple(r[c] for c in TRADE_COLS),
            )
            inserted += cur.rowcount
        # Move the id counter past the highest id, so the next new trade
        # doesn't reuse an id that came from SQLite.
        conn.execute(
            "SELECT setval(pg_get_serial_sequence('trades', 'id'), "
            "COALESCE(MAX(id), 1), MAX(id) IS NOT NULL) FROM trades"
        )
    return len(rows), inserted


def migrate_ml() -> dict[str, tuple[int, int]]:
    out: dict[str, tuple[int, int]] = {}
    if not ML_DB.exists():
        print(f"  {ML_DB.name}: not found, skipped")
        return out

    preds = _sqlite_rows(ML_DB, "predictions")
    placeholders = ", ".join(["%s"] * len(PRED_COLS))
    n = 0
    with connection() as conn:
        for r in preds:
            vals = [r[c] for c in PRED_COLS]
            ci = PRED_COLS.index("correct")
            vals[ci] = None if vals[ci] is None else bool(vals[ci])  # 0/1 -> boolean
            n += conn.execute(
                f"INSERT INTO ml_predictions ({', '.join(PRED_COLS)}) VALUES ({placeholders}) "
                "ON CONFLICT (candle_time) DO NOTHING",
                vals,
            ).rowcount
    out["ml_predictions"] = (len(preds), n)

    days = _sqlite_rows(ML_DB, "daily_summary")
    n = 0
    with connection() as conn:
        for r in days:
            n += conn.execute(
                "INSERT INTO ml_daily_summary (day, n, agg_json) VALUES (%s, %s, %s) "
                "ON CONFLICT (day) DO NOTHING",
                (r["day"], r["n"], Jsonb(json.loads(r["agg_json"]))),  # text -> JSONB
            ).rowcount
    out["ml_daily_summary"] = (len(days), n)

    meta = _sqlite_rows(ML_DB, "meta")
    n = 0
    with connection() as conn:
        for r in meta:
            n += conn.execute(
                "INSERT INTO ml_meta (key, value) VALUES (%s, %s) ON CONFLICT (key) DO NOTHING",
                (r["key"], Jsonb(json.loads(r["value"]))),
            ).rowcount
    out["ml_meta"] = (len(meta), n)
    return out


def main() -> int:
    print("SS Neural - SQLite -> PostgreSQL migration\n")
    open_pool()
    try:
        # Create the PostgreSQL tables (same code the backend runs at startup)
        trade_store.init_db()
        ml_eval_store.init_db()

        print("Copying data...")
        results = {"trades": migrate_trades(), **migrate_ml()}

        print(f"\n  {'table':<18}{'in SQLite':>10}{'copied now':>12}{'in PostgreSQL':>15}")
        ok = True
        for table, (src, copied) in results.items():
            total = _count(table)
            flag = "" if total >= src else "   <-- fewer rows than SQLite!"
            ok = ok and total >= src
            print(f"  {table:<18}{src:>10}{copied:>12}{total:>15}{flag}")
        print(
            "\nDone. All rows are in PostgreSQL." if ok
            else "\nWARNING: some tables have fewer rows than SQLite - check the output above."
        )
        print("The SQLite files in backend/data were not changed; keep them as a backup.")
        return 0 if ok else 1
    finally:
        close_pool()


if __name__ == "__main__":
    raise SystemExit(main())
