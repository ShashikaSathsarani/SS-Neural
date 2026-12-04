"""Converter rate caching: shared caches, independent sources, last-good
fallback with retry backoff (backend/app/api/converter.py)."""
import asyncio
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.api import converter as conv  # noqa: E402


class Clock:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def time(self):
        return self.t


@pytest.fixture
def env(monkeypatch):
    conv._fx = conv._Cache()
    conv._crypto = conv._Cache()
    clock = Clock()
    monkeypatch.setattr(conv.time, "time", clock.time)
    calls = {"fx": 0, "crypto": 0}
    state = {"fx_fail": False, "crypto_fail": False}

    async def fake_fx(client):
        calls["fx"] += 1
        if state["fx_fail"]:
            raise RuntimeError("429 Too Many Requests")
        return {"USD": 1.0, "LKR": 1 / 300.0}, 1_000_000 - 3600

    async def fake_crypto(client):
        calls["crypto"] += 1
        if state["crypto_fail"]:
            raise RuntimeError("Binance down")
        return {"USDT": 1.0, "USDC": 1.0, "BTC": 90_000.0}

    monkeypatch.setattr(conv, "_fetch_fx", fake_fx)
    monkeypatch.setattr(conv, "_fetch_crypto", fake_crypto)
    return clock, calls, state


def rates():
    return asyncio.run(conv.get_rates())


def test_fx_cached_for_hours_crypto_for_seconds(env):
    clock, calls, _ = env
    r = rates()
    assert r["fiats"]["LKR"] == 1 / 300.0 and r["cryptos"]["BTC"] == 90_000.0
    assert r["fiat"]["updatedAt"] == 1_000_000 - 3600  # the source's own time
    assert r["attribution"]["url"].startswith("https://www.exchangerate-api.com")
    for _ in range(5):  # many polls within 30 s: no new calls
        clock.t += 5
        rates()
    assert calls == {"fx": 1, "crypto": 1}
    clock.t += 31  # crypto expires, fx does not
    rates()
    assert calls == {"fx": 1, "crypto": 2}
    clock.t += conv.FX_TTL  # fx expires
    rates()
    assert calls["fx"] == 2


def test_fx_failure_keeps_last_rates_and_backs_off(env):
    clock, calls, state = env
    rates()
    state["fx_fail"] = True
    clock.t += conv.FX_TTL + 1
    r = rates()
    assert r["fiats"]["LKR"] == 1 / 300.0  # last good rates still served
    assert r["fiat"]["stale"] is True and "429" in r["fiat"]["error"]
    assert calls["fx"] == 2
    clock.t += 60  # within the 20-minute backoff: no new call
    rates()
    assert calls["fx"] == 2
    state["fx_fail"] = False
    clock.t += conv.FX_RETRY
    r = rates()
    assert calls["fx"] == 3 and r["fiat"]["stale"] is False and r["fiat"]["error"] is None


def test_crypto_works_when_fx_never_loaded(env):
    _, _, state = env
    state["fx_fail"] = True
    r = rates()
    assert r["fiat"]["available"] is False
    assert r["fiats"] == {"USD": 1.0}
    assert r["cryptos"]["BTC"] == 90_000.0 and r["crypto"]["available"] is True


def test_fx_works_when_crypto_down(env):
    _, _, state = env
    state["crypto_fail"] = True
    r = rates()
    assert r["crypto"]["available"] is False
    assert r["cryptos"] == {"USDT": 1.0, "USDC": 1.0}
    assert r["fiats"]["LKR"] == 1 / 300.0


def test_502_only_when_nothing_ever_loaded(env):
    _, _, state = env
    state["fx_fail"] = state["crypto_fail"] = True
    with pytest.raises(conv.HTTPException) as e:
        rates()
    assert e.value.status_code == 502
