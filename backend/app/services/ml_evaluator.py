"""Background job: log ML predictions, check them against reality, trim the log.

Runs as an asyncio task started in the FastAPI lifespan (like the
paper-trading bot). Every ``POLL_SECONDS`` it:

1. LOG     - asks the predictor for the current prediction (through the
             backend's hourly cache) and stores it if it is for a new candle.
             This happens in the backend, so predictions are logged even when
             no browser has the web app open.
2. RESOLVE - for every pending prediction whose next hourly candle has
             closed, fetches that candle from Binance and records whether the
             market actually went UP or DOWN, and whether the model was right.
3. TRIM    - once a day, folds old detailed rows into daily summaries and
             deletes them (see ml_eval_store.trim).

If the predictor is offline, step 1 is skipped quietly and steps 2-3 still run.
Hours when the backend is not running are simply not logged; they don't
distort the accuracy, there are just fewer predictions.
"""
from __future__ import annotations

import asyncio
import logging
import time

from ..config import settings
from . import ml
from . import ml_eval_store as store
from .binance import binance

logger = logging.getLogger("ss-neural.ml-evaluator")

SYMBOL = "BTCUSDT"           # the LSTM only covers BTC/USDT 1h
INTERVAL = "1h"
POLL_SECONDS = 120
TRIM_EVERY_SECONDS = 24 * 3600
MAX_KLINES = 1000            # Binance max per request (~41 days of 1h candles)

_task: asyncio.Task | None = None
_last_trim = 0.0
_predictor_was_down = False


async def _log_current_prediction() -> None:
    global _predictor_was_down
    try:
        pred = await ml.get_prediction()
    except ml.MLServiceError as exc:
        if not _predictor_was_down:
            logger.info("ML evaluator: predictor unavailable, not logging (%s)", exc.detail)
        _predictor_was_down = True
        return
    _predictor_was_down = False
    if store.log_prediction(pred):
        logger.info(
            "ML evaluator: logged prediction for candle %s (P(up)=%.3f, %s)",
            pred["signal_candle_time"], pred["prob_up"], pred["signal"],
        )


async def _resolve_due() -> None:
    due = store.due_pending()
    if not due:
        return
    now = time.time()
    oldest = due[0]["candle_time"]
    hours_needed = int((now - oldest) // store.HOUR) + 3
    klines = await binance.fetch_klines(SYMBOL, INTERVAL, limit=min(MAX_KLINES, hours_needed))
    close_by_open = {int(k["time"]): k["close"] for k in klines}
    first_open = min(close_by_open) if close_by_open else now

    expired = []
    for row in due:
        next_open = row["candle_time"] + store.HOUR
        nxt = close_by_open.get(next_open)
        if nxt is not None:
            store.resolve(row["candle_time"], row["close_price"], nxt, row["prediction"])
        elif next_open < first_open:
            expired.append(row["candle_time"])  # older than Binance gave us
    store.expire(expired)
    logger.info("ML evaluator: resolved %d, expired %d", len(due) - len(expired), len(expired))


def _trim_if_due() -> None:
    global _last_trim
    if time.time() - _last_trim < TRIM_EVERY_SECONDS:
        return
    result = store.trim(settings.ml_log_retention_days, settings.ml_summary_retention_days)
    _last_trim = time.time()
    if result["deleted_rows"] or result["deleted_summary_days"]:
        logger.info("ML evaluator: trimmed log %s", result)


async def _tick() -> None:
    await _log_current_prediction()
    await _resolve_due()
    _trim_if_due()


async def _run() -> None:
    while True:
        try:
            await _tick()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # never let one bad tick kill the loop
            logger.warning("ML evaluator tick failed: %s: %s", exc.__class__.__name__, exc)
        await asyncio.sleep(POLL_SECONDS)


def start() -> None:
    global _task
    store.init_db()
    if _task is None or _task.done():
        _task = asyncio.create_task(_run())


async def stop() -> None:
    global _task
    if _task is not None:
        _task.cancel()
        try:
            await _task
        except asyncio.CancelledError:
            pass
        _task = None
