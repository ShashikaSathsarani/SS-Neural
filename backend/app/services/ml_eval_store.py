"""Live evaluation store for the ML direction predictor.

Every hourly prediction is logged here, later compared with what the market
actually did, and finally trimmed so the log never grows forever.

Lifecycle of one row in ``ml_predictions``:

    PENDING  -> logged; waiting for the NEXT hourly candle to close
    RESOLVED -> next close known; ``actual`` (UP/DOWN) and ``correct`` filled
    EXPIRED  -> could not be resolved (e.g. the app was off for too long)

"Actually went UP" uses exactly the training target of the LSTM:
next candle's close > the close of the candle the prediction was made from (ties count as DOWN).

Log trimming (``trim``)
-----------------------
* Detailed rows older than ``ml_log_retention_days`` (default 90) are folded
  into one compact row per UTC day in ``ml_daily_summary`` and then deleted.
* Daily summaries older than ``ml_summary_retention_days`` (default 730) are
  deleted too.
* Freed space is reclaimed by PostgreSQL's autovacuum (no manual VACUUM).

The daily summaries keep only counts (confusion matrix, calibration buckets,
per-regime hits), which is enough to keep computing ALL-TIME accuracy,
balanced accuracy, baseline and calibration after the detailed rows are gone.
At 24 predictions/day the detailed table holds ~2,200 rows at most.

Storage: PostgreSQL tables ml_predictions, ml_daily_summary and ml_meta, in
the same database as ``trades`` (connection from DATABASE_URL, see app/db.py).
Migrated from SQLite (backend/data/ml_eval.db); old rows can be copied with
scripts/migrate_sqlite_to_pg.py. Times are unix seconds, UTC.
"""
from __future__ import annotations

import math
import time
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping

import psycopg
from psycopg.types.json import Jsonb

from ..db import connection

HOUR = 3600
DAY = 86400
CALIB_BUCKET = 0.05  # calibration bucket width for P(up)


# ── schema ───────────────────────────────────────────────────────────────────

def init_db() -> None:
    """Create the tables if they don't exist. Called once on startup.

    Types vs the SQLite version: REAL -> DOUBLE PRECISION (PostgreSQL's REAL
    keeps only ~6 digits), INTEGER times -> BIGINT, correct -> BOOLEAN,
    JSON text -> JSONB (stored as real JSON, queryable in SQL).
    """
    with connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ml_predictions (
                candle_time      BIGINT PRIMARY KEY,         -- open time of the closed candle used
                close_price      DOUBLE PRECISION NOT NULL,  -- its close
                prob_up          DOUBLE PRECISION NOT NULL,
                prediction       TEXT    NOT NULL,           -- UP | DOWN (raw 0.5 cut-off)
                signal           TEXT    NOT NULL,           -- UP | DOWN | NO_SIGNAL
                regime           TEXT,
                conf_threshold   DOUBLE PRECISION,
                model_trained_on TEXT,
                logged_at        DOUBLE PRECISION NOT NULL,
                status           TEXT    NOT NULL DEFAULT 'PENDING',  -- PENDING|RESOLVED|EXPIRED
                next_close       DOUBLE PRECISION,
                actual           TEXT,                       -- UP | DOWN
                correct          BOOLEAN,                    -- raw prediction vs actual
                resolved_at      DOUBLE PRECISION
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_ml_pred_status ON ml_predictions(status)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ml_daily_summary (
                day      TEXT PRIMARY KEY,                   -- YYYY-MM-DD (UTC, by candle_time)
                n        INTEGER NOT NULL,
                agg_json JSONB   NOT NULL                    -- see empty_agg()
            )
            """
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS ml_meta (key TEXT PRIMARY KEY, value JSONB NOT NULL)"
        )


def _set_meta(conn: psycopg.Connection, key: str, value: Any) -> None:
    conn.execute(
        "INSERT INTO ml_meta(key, value) VALUES(%s, %s) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, Jsonb(value)),
    )


def _get_meta(conn: psycopg.Connection, key: str, default: Any = None) -> Any:
    row = conn.execute("SELECT value FROM ml_meta WHERE key = %s", (key,)).fetchone()
    return row["value"] if row else default  # JSONB comes back already decoded


# ── writing ──────────────────────────────────────────────────────────────────

def _iso_to_unix(iso: str) -> int:
    dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp())


def log_prediction(pred: dict) -> bool:
    """Store a prediction from the predictor's /predict JSON.

    Returns True if it was new. The same candle is never logged twice.
    """
    candle_time = _iso_to_unix(pred["signal_candle_time"])
    now = time.time()
    with connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO ml_predictions
              (candle_time, close_price, prob_up, prediction, signal, regime,
               conf_threshold, model_trained_on, logged_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (candle_time) DO NOTHING
            """,
            (
                candle_time,
                float(pred["close_price"]),
                float(pred["prob_up"]),
                pred["prediction"],
                pred["signal"],
                pred.get("regime"),
                pred.get("confidence_threshold"),
                pred.get("model_trained_on"),
                now,
            ),
        )
        inserted = cur.rowcount > 0
        if inserted and _get_meta(conn, "logging_since") is None:
            _set_meta(conn, "logging_since", candle_time)
        return inserted


def due_pending(now: float | None = None) -> list[dict]:
    """Pending predictions whose NEXT candle has closed (candle_time + 2h)."""
    now = time.time() if now is None else now
    with connection() as conn:
        return conn.execute(
            "SELECT * FROM ml_predictions WHERE status = 'PENDING' AND candle_time + %s <= %s "
            "ORDER BY candle_time",
            (2 * HOUR, now),
        ).fetchall()


def resolve(candle_time: int, close_price: float, next_close: float,
            prediction: str) -> None:
    actual = "UP" if next_close > close_price else "DOWN"
    with connection() as conn:
        conn.execute(
            "UPDATE ml_predictions SET status='RESOLVED', next_close=%s, actual=%s, "
            "correct=%s, resolved_at=%s WHERE candle_time=%s AND status='PENDING'",
            (next_close, actual, actual == prediction, time.time(), candle_time),
        )


def expire(candle_times: Iterable[int]) -> None:
    ids = [(int(t),) for t in candle_times]
    if not ids:
        return
    with connection() as conn, conn.cursor() as cur:
        cur.executemany(
            "UPDATE ml_predictions SET status='EXPIRED' WHERE candle_time=%s AND status='PENDING'",
            ids,
        )


# ── aggregation (shared by live stats and daily summaries) ───────────────────

def empty_agg() -> dict:
    return {
        "n": 0, "correct": 0, "actual_up": 0,
        "tp": 0, "tn": 0, "fp": 0, "fn": 0,          # positive class = UP
        "sig_n": 0, "sig_correct": 0,
        "sig_tp": 0, "sig_tn": 0, "sig_fp": 0, "sig_fn": 0,
        "brier_sum": 0.0,
        "calib": {},     # bucket "0.55" -> [n, actual_up_count, prob_sum]
        "regime": {},    # regime -> [n, correct]
    }


def _add_row(agg: dict, r: Mapping[str, Any]) -> None:
    pred_up = r["prediction"] == "UP"
    act_up = r["actual"] == "UP"
    p = float(r["prob_up"])
    agg["n"] += 1
    agg["correct"] += int(pred_up == act_up)
    agg["actual_up"] += int(act_up)
    key = ("tp" if act_up else "fp") if pred_up else ("fn" if act_up else "tn")
    agg[key] += 1
    if r["signal"] in ("UP", "DOWN"):
        sig_up = r["signal"] == "UP"
        agg["sig_n"] += 1
        agg["sig_correct"] += int(sig_up == act_up)
        skey = ("sig_tp" if act_up else "sig_fp") if sig_up else ("sig_fn" if act_up else "sig_tn")
        agg[skey] += 1
    agg["brier_sum"] += (p - (1.0 if act_up else 0.0)) ** 2
    b = f"{math.floor(p / CALIB_BUCKET) * CALIB_BUCKET:.2f}"
    c = agg["calib"].setdefault(b, [0, 0, 0.0])
    c[0] += 1
    c[1] += int(act_up)
    c[2] += p
    reg = r["regime"] or "unknown"
    g = agg["regime"].setdefault(reg, [0, 0])
    g[0] += 1
    g[1] += int(pred_up == act_up)


def merge_agg(a: dict, b: dict) -> dict:
    out = empty_agg()
    for k, v in out.items():
        if isinstance(v, (int, float)):
            out[k] = a.get(k, 0) + b.get(k, 0)
    for field, width in (("calib", 3), ("regime", 2)):
        for src in (a, b):
            for key, vals in src.get(field, {}).items():
                cur = out[field].setdefault(key, [0] * width)
                for i in range(width):
                    cur[i] += vals[i]
    return out


def _ratio(num: float, den: float) -> float | None:
    return num / den if den else None


def finalize(agg: dict) -> dict:
    """Turn raw counts into the metrics shown in the UI."""
    n = agg["n"]
    tpr = _ratio(agg["tp"], agg["tp"] + agg["fn"])      # recall on real UP hours
    tnr = _ratio(agg["tn"], agg["tn"] + agg["fp"])      # recall on real DOWN hours
    bal = (tpr + tnr) / 2 if tpr is not None and tnr is not None else None
    s_tpr = _ratio(agg["sig_tp"], agg["sig_tp"] + agg["sig_fn"])
    s_tnr = _ratio(agg["sig_tn"], agg["sig_tn"] + agg["sig_fp"])
    s_bal = (s_tpr + s_tnr) / 2 if s_tpr is not None and s_tnr is not None else None
    up_rate = _ratio(agg["actual_up"], n)
    acc = _ratio(agg["correct"], n)
    calib = [
        {
            "bucket": float(k),
            "n": v[0],
            "mean_prob_up": v[2] / v[0],
            "actual_up_rate": v[1] / v[0],
        }
        for k, v in sorted(agg["calib"].items(), key=lambda kv: float(kv[0]))
        if v[0]
    ]
    regimes = [
        {"regime": k, "n": v[0], "accuracy": v[1] / v[0]}
        for k, v in sorted(agg["regime"].items())
        if v[0]
    ]
    return {
        "n": n,
        "accuracy": acc,
        # ±1 standard error in accuracy points — how noisy the estimate is
        "accuracy_std_error": math.sqrt(acc * (1 - acc) / n) if n and acc is not None else None,
        "balanced_accuracy": bal,
        "actual_up_rate": up_rate,
        # Baselines the model must beat to be useful at all
        "baseline_always_up": up_rate,
        "baseline_majority": max(up_rate, 1 - up_rate) if up_rate is not None else None,
        "signals": {
            "n": agg["sig_n"],
            "coverage": _ratio(agg["sig_n"], n),
            "accuracy": _ratio(agg["sig_correct"], agg["sig_n"]),
            "balanced_accuracy": s_bal,
        },
        "brier_score": _ratio(agg["brier_sum"], n),  # 0.25 = coin flip; lower is better
        "confusion": {k: agg[k] for k in ("tp", "tn", "fp", "fn")},
        "calibration": calib,
        "by_regime": regimes,
    }


# ── reading ──────────────────────────────────────────────────────────────────

def _row_dict(r: Mapping[str, Any]) -> dict:
    d = dict(r)
    d["candle_time_iso"] = datetime.fromtimestamp(d["candle_time"], timezone.utc).isoformat()
    d["correct"] = None if d["correct"] is None else bool(d["correct"])
    return d


def history(limit: int = 50) -> list[dict]:
    with connection() as conn:
        rows = conn.execute(
            "SELECT * FROM ml_predictions ORDER BY candle_time DESC LIMIT %s", (limit,)
        ).fetchall()
    return [_row_dict(r) for r in rows]


def _agg_since(conn: psycopg.Connection, since: float) -> dict:
    agg = empty_agg()
    for r in conn.execute(
        "SELECT prediction, signal, actual, prob_up, regime FROM ml_predictions "
        "WHERE status = 'RESOLVED' AND candle_time >= %s",
        (since,),
    ):
        _add_row(agg, r)
    return agg


def performance(retention_days: int, summary_retention_days: int,
                now: float | None = None) -> dict:
    now = time.time() if now is None else now
    with connection() as conn:
        windows = {
            "24h": finalize(_agg_since(conn, now - DAY)),
            "7d": finalize(_agg_since(conn, now - 7 * DAY)),
            "30d": finalize(_agg_since(conn, now - 30 * DAY)),
        }
        # All-time = detailed rows still kept + summaries of trimmed days.
        # Trimming moves whole days from one to the other, so nothing is
        # counted twice.
        all_time = _agg_since(conn, 0)
        oldest_summary = None
        for r in conn.execute("SELECT day, agg_json FROM ml_daily_summary ORDER BY day"):
            oldest_summary = oldest_summary or r["day"]
            all_time = merge_agg(all_time, r["agg_json"])
        windows["all_time"] = finalize(all_time)

        counts = {
            row["status"]: row["c"]
            for row in conn.execute(
                "SELECT status, COUNT(*) AS c FROM ml_predictions GROUP BY status"
            )
        }
        # Rows are dicts now, so the count needs a name (was .fetchone()[0])
        summary_days = conn.execute(
            "SELECT COUNT(*) AS c FROM ml_daily_summary"
        ).fetchone()["c"]
        since = _get_meta(conn, "logging_since")
        last_trim = _get_meta(conn, "last_trim")

    return {
        "windows": windows,
        "log": {
            "pending": counts.get("PENDING", 0),
            "resolved_kept": counts.get("RESOLVED", 0),
            "expired_kept": counts.get("EXPIRED", 0),
            "summary_days": summary_days,
            "oldest_summary_day": oldest_summary,
            "logging_since": (
                datetime.fromtimestamp(since, timezone.utc).isoformat() if since else None
            ),
            "last_trim": last_trim,
        },
        "retention": {
            "detailed_days": retention_days,
            "summary_days": summary_retention_days,
        },
        "definition": (
            "Correct = the predicted direction matches what the predicted "
            "candle did: UP if it closed above the previous candle's close "
            "(the model's training target), otherwise DOWN (ties count as "
            "DOWN)."
        ),
    }


# ── trimming ─────────────────────────────────────────────────────────────────

def trim(retention_days: int, summary_retention_days: int,
         now: float | None = None) -> dict:
    """Fold old detailed rows into daily summaries, then delete them.

    The cut-off is aligned to a UTC midnight so whole days are moved at once
    and a day is never split between the two tables.
    """
    now = time.time() if now is None else now
    cutoff = int((now - retention_days * DAY) // DAY * DAY)
    summary_cutoff_day = datetime.fromtimestamp(
        (now - summary_retention_days * DAY) // DAY * DAY, timezone.utc
    ).strftime("%Y-%m-%d")

    # One transaction: if anything fails, nothing is deleted.
    with connection() as conn:
        rows = conn.execute(
            "SELECT candle_time, prediction, signal, actual, prob_up, regime "
            "FROM ml_predictions WHERE status = 'RESOLVED' AND candle_time < %s",
            (cutoff,),
        ).fetchall()
        by_day: dict[str, dict] = {}
        for r in rows:
            day = datetime.fromtimestamp(r["candle_time"], timezone.utc).strftime("%Y-%m-%d")
            _add_row(by_day.setdefault(day, empty_agg()), r)

        for day, agg in by_day.items():
            old = conn.execute(
                "SELECT agg_json FROM ml_daily_summary WHERE day = %s FOR UPDATE", (day,)
            ).fetchone()
            if old:  # never lose counts if a day is summarised twice
                agg = merge_agg(old["agg_json"], agg)
            conn.execute(
                "INSERT INTO ml_daily_summary(day, n, agg_json) VALUES(%s, %s, %s) "
                "ON CONFLICT(day) DO UPDATE SET n = excluded.n, agg_json = excluded.agg_json",
                (day, agg["n"], Jsonb(agg)),
            )

        # Detailed rows: resolved ones were summarised above; pending and
        # expired ones that old can never count, so they just go.
        deleted_rows = conn.execute(
            "DELETE FROM ml_predictions WHERE candle_time < %s", (cutoff,)
        ).rowcount
        deleted_days = conn.execute(
            "DELETE FROM ml_daily_summary WHERE day < %s", (summary_cutoff_day,)
        ).rowcount
        result = {
            "at": datetime.fromtimestamp(now, timezone.utc).isoformat(),
            "summarised_days": len(by_day),
            "deleted_rows": deleted_rows,
            "deleted_summary_days": deleted_days,
        }
        _set_meta(conn, "last_trim", result)
        # No VACUUM: PostgreSQL's autovacuum reclaims the space by itself
        # (and VACUUM can't run inside a transaction anyway).
    return result
