"""Background trade manager — the paper-trading bot's brain.

Runs as an asyncio task started in the FastAPI lifespan. Every 60 seconds
it:

1. Fetches fresh klines for each monitored symbol.
2. Runs the strategy engine (``analyze``) to find signals.
3. Opens NEW trades for signals not already tracked in the store.
4. Checks every OPEN trade against the latest candle — if the high/low
   touched the TP or SL level, the trade is closed (TARGET or STOP).
5. Timeouts: trades older than ``max_trade_bars`` candles without a
   resolution are closed at the current close price as TIMEOUT.

This is what makes the bot a *paper-trading bot* rather than a one-shot
backtest: it maintains persistent state, opens/closes trades in real
time as the market moves, and accumulates a permanent trade history in
the SQLite store.
"""

from __future__ import annotations

import asyncio
import logging
from typing import List

from . import indicators as ind
from . import strategy as strat
from . import trade_store as store

logger = logging.getLogger("ss-neural.trade-manager")

# Symbols monitored by default. The user can grow this list later.
DEFAULT_SYMBOLS: List[str] = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT"]
DEFAULT_INTERVAL = "1h"
POLL_SECONDS = 60  # how often the manager checks the market
KLINES_LIMIT = 600  # how many candles to fetch per poll
MAX_TRADE_BARS = 60  # timeout after this many candles without TP/SL hit

_manager_task: asyncio.Task | None = None
_running = False


async def _fetch_klines(symbol: str, interval: str, limit: int) -> list[dict]:
    """Fetch klines via the shared Binance client (already normalised to dicts)."""
    from .binance import binance

    # binance.fetch_klines returns [{time, open, high, low, close, volume}, ...]
    # already in the format we need — no further parsing required.
    return await binance.fetch_klines(symbol, interval, limit)


async def _tick():
    """One monitoring cycle — run for every symbol, then check open trades."""
    from .binance import binance

    params = strat.DEFAULT_PARAMS

    for symbol in DEFAULT_SYMBOLS:
        try:
            logger.debug("trade_manager: fetching klines for %s", symbol)
            klines = await _fetch_klines(symbol, DEFAULT_INTERVAL, KLINES_LIMIT)
            logger.debug("trade_manager: got %d klines for %s", len(klines), symbol)
            if len(klines) < 50:
                logger.warning("trade_manager: insufficient klines for %s: %d", symbol, len(klines))
                continue

            # 1. Find signals → open new trades
            signals = strat.analyze(klines, symbol, params)
            logger.debug("trade_manager: %s signals found for %s", len(signals), symbol)
            for sig in signals[-5:]:
                store.open_trade(sig, DEFAULT_INTERVAL)

            # 2. Check open trades for this symbol against latest candle
            latest = klines[-1]
            open_trades = [t for t in store.get_open_trades() if t.symbol == symbol]
            logger.debug("trade_manager: %d open trades for %s", len(open_trades), symbol)
            for trade in open_trades:
                _check_trade_against_candles(trade, klines)

        except Exception as exc:
            logger.warning(
                "trade_manager tick failed for %s: %s: %r", symbol, type(exc).__name__, exc
            )


def _check_trade_against_candles(trade: store.Trade, klines: list[dict]):
    """Walk candles after the trade's entry_time and check for TP/SL hits."""
    # Find candles after the entry
    entry_idx = None
    for i, k in enumerate(klines):
        if k["time"] == trade.entry_time:
            entry_idx = i
            break

    if entry_idx is None:
        # Entry candle not in window — check the latest candle only
        _check_trade_against_latest(trade, klines[-1])
        return

    long = trade.direction == "BUY"
    end_idx = min(len(klines) - 1, entry_idx + MAX_TRADE_BARS)

    for j in range(entry_idx + 1, end_idx + 1):
        k = klines[j]
        stop_hit = (long and k["low"] <= trade.stop) or (not long and k["high"] >= trade.stop)
        target_hit = (long and k["high"] >= trade.target) or (not long and k["low"] <= trade.target)

        if stop_hit and target_hit:
            # Ambiguous → assume stop first (worst case)
            store.close_trade(trade.id, "STOP", trade.stop, k["time"])
            logger.info("CLOSED STOP %s %s @ %s", trade.symbol, trade.direction, trade.stop)
            return
        if target_hit:
            store.close_trade(trade.id, "TARGET", trade.target, k["time"])
            logger.info("CLOSED TARGET %s %s @ %s", trade.symbol, trade.direction, trade.target)
            return
        if stop_hit:
            store.close_trade(trade.id, "STOP", trade.stop, k["time"])
            logger.info("CLOSED STOP %s %s @ %s", trade.symbol, trade.direction, trade.stop)
            return

    # No hit yet — check if trade is older than MAX_TRADE_BARS candles
    if end_idx >= entry_idx + MAX_TRADE_BARS:
        latest = klines[end_idx]
        store.close_trade(trade.id, "TIMEOUT", latest["close"], latest["time"])
        logger.info("CLOSED TIMEOUT %s %s @ %s", trade.symbol, trade.direction, latest["close"])


def _check_trade_against_latest(trade: store.Trade, latest: dict):
    """For trades whose entry candle scrolled out of the window, check
    only the latest candle."""
    long = trade.direction == "BUY"
    stop_hit = (long and latest["low"] <= trade.stop) or (not long and latest["high"] >= trade.stop)
    target_hit = (long and latest["high"] >= trade.target) or (
        not long and latest["low"] <= trade.target
    )

    if stop_hit and target_hit:
        store.close_trade(trade.id, "STOP", trade.stop, latest["time"])
    elif target_hit:
        store.close_trade(trade.id, "TARGET", trade.target, latest["time"])
    elif stop_hit:
        store.close_trade(trade.id, "STOP", trade.stop, latest["time"])


async def _run():
    """The main loop — runs forever until stopped."""
    logger.info("Trade manager started — monitoring %s", DEFAULT_SYMBOLS)
    while _running:
        try:
            await _tick()
        except Exception as exc:
            logger.error("trade_manager cycle error: %s", exc)
        await asyncio.sleep(POLL_SECONDS)


def start_trade_manager():
    """Called from the FastAPI lifespan to start the background bot."""
    global _manager_task, _running
    store.init_db()
    _running = True
    _manager_task = asyncio.create_task(_run())


async def stop_trade_manager():
    """Called on shutdown to cleanly stop the background task."""
    global _running, _manager_task
    _running = False
    if _manager_task:
        _manager_task.cancel()
        try:
            await _manager_task
        except (asyncio.CancelledError, Exception):
            pass
        _manager_task = None
