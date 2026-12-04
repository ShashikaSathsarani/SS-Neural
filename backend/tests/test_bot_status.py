"""Paper bot heartbeat (trade_manager.STATUS) used by /api/bot/status."""
import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.services import trade_manager as tm  # noqa: E402


def _klines(n=120):
    return [{"time": float(i * 3600), "closeTime": float(i * 3600 + 3599.999), "open": 100.0,
             "high": 100.0, "low": 100.0, "close": 100.0, "volume": 1.0} for i in range(n)]


def _reset():
    for k in tm.STATUS:
        tm.STATUS[k] = None


def test_tick_records_a_healthy_check(monkeypatch):
    _reset()

    async def fetch(symbol, interval, limit):
        return _klines()

    monkeypatch.setattr(tm, "_fetch_klines", fetch)
    monkeypatch.setattr(tm.store, "get_open_trades", lambda: [])
    asyncio.run(tm._tick())
    assert tm.STATUS["lastCheckAt"] is not None
    assert tm.STATUS["lastCheckOk"] is True
    assert tm.STATUS["lastError"] is None


def test_tick_records_a_failing_symbol(monkeypatch):
    _reset()

    async def fetch(symbol, interval, limit):
        if symbol == "ETHUSDT":
            raise ConnectionError("Binance unreachable")
        return _klines()

    monkeypatch.setattr(tm, "_fetch_klines", fetch)
    monkeypatch.setattr(tm.store, "get_open_trades", lambda: [])
    asyncio.run(tm._tick())
    assert tm.STATUS["lastCheckOk"] is False
    assert "ETHUSDT" in tm.STATUS["lastError"] and "Binance unreachable" in tm.STATUS["lastError"]
    assert tm.STATUS["lastErrorAt"] is not None
