"""Portfolio route: the paper-trading bot's real results (Portfolio page).

``GET /api/portfolio`` returns

- ``bot``: what the bot trades (symbols, interval) and when it started;
- ``account``: $10,000 paper account built from the bot's CLOSED trades
  (2% risk per trade, exit order), equity curve, and closed-trade
  statistics including a per-symbol breakdown;
- ``comparison``: the bot's trades next to a backtest of the same closed
  candles and period, per symbol and in total (matched / missed / extra /
  different outcomes). Cached for ``COMPARE_TTL`` seconds because it
  fetches ~1000 candles per symbol.

Full trade lists come from ``/api/trades``.
"""
from __future__ import annotations

import asyncio
import time

from fastapi import APIRouter

from ..models.schemas import sanitize
from ..services import portfolio as pf
from ..services import trade_store as store
from ..services.binance import binance
from ..services.strategy import closed_klines
from ..services.trade_manager import DEFAULT_INTERVAL, DEFAULT_SYMBOLS

router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])

COMPARE_TTL = 120
_compare_cache: dict = {"at": 0.0, "key": None, "data": None}
_compare_lock = asyncio.Lock()


async def _comparison(trades: list[dict]) -> dict | None:
    if not trades:
        return None
    first = min(t["signal"]["time"] for t in trades)
    key = (len(trades), first, max(t.get("id") or 0 for t in trades))
    now = time.time()
    if _compare_cache["data"] is not None and _compare_cache["key"] == key and now - _compare_cache["at"] < COMPARE_TTL:
        return _compare_cache["data"]
    async with _compare_lock:
        if _compare_cache["data"] is not None and _compare_cache["key"] == key and time.time() - _compare_cache["at"] < COMPARE_TTL:
            return _compare_cache["data"]
        candles: dict[str, list[dict]] = {}
        errors: dict[str, str] = {}
        for sym in DEFAULT_SYMBOLS:
            try:
                candles[sym] = closed_klines(
                    await binance.fetch_klines(sym, DEFAULT_INTERVAL, pf.COMPARE_CANDLES)
                )
            except Exception as exc:  # noqa: BLE001 - report per symbol
                errors[sym] = str(exc)
        # Compare from the bot's first trade, but never before the backtest has
        # enough candles to warm its indicators up.
        earliest_ok = max(
            (k[pf.WARMUP_CANDLES]["time"] for k in candles.values() if len(k) > pf.WARMUP_CANDLES),
            default=first,
        )
        window_start = max(first, earliest_ok)
        rows = [
            pf.compare_symbol(
                sym,
                [t for t in trades if t["signal"]["symbol"] == sym],
                candles[sym],
                window_start,
            )
            for sym in DEFAULT_SYMBOLS
            if sym in candles
        ]
        data = {
            "windowStart": window_start,
            "windowEnd": max((k[-1]["closeTime"] for k in candles.values() if k), default=None),
            "clamped": window_start > first,
            "symbols": rows,
            "total": pf.compare_total(rows),
            "errors": errors,
        }
        _compare_cache.update(at=time.time(), key=key, data=data)
        return data


@router.get("")
async def get_portfolio():
    rows = store.get_all_trades(5000)
    trades = [t.to_dict() for t in rows]
    created = [t.created_at for t in rows]
    return sanitize(
        {
            "bot": {
                "symbols": DEFAULT_SYMBOLS,
                "interval": DEFAULT_INTERVAL,
                "firstTradeAt": min(created) if created else None,
            },
            "account": pf.account(trades),
            "comparison": await _comparison(trades),
        }
    )
