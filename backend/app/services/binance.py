"""Async Binance REST client (httpx).

Wraps the public Binance REST endpoints used by the dashboard:
klines, 24h ticker (single and many), and depth. All network work is async so
it never blocks the FastAPI event loop.
"""
from __future__ import annotations

import json
from typing import Sequence

import httpx

from ..config import settings


class BinanceClient:
    """Thin async wrapper around the Binance public REST API."""

    def __init__(self, base: str | None = None) -> None:
        self._base = base or settings.binance_rest
        self._client: httpx.AsyncClient | None = None

    async def _get(self, path: str, params: dict | None = None) -> object:
        if self._client is None:
            self._client = httpx.AsyncClient(base_url=self._base, timeout=10.0)
        resp = await self._client.get(path, params=params)
        resp.raise_for_status()
        return resp.json()

    async def fetch_klines(
        self, symbol: str, interval: str, limit: int = 300
    ) -> list[dict]:
        """GET /api/v3/klines -> list of normalized kline dicts (time in seconds).

        ``time`` is the candle's OPEN time; ``closeTime`` is when it closes
        (Binance gives the last millisecond, e.g. 10:59:59.999 for the 10:00
        1h candle). The last candle returned is usually still forming — use
        ``strategy.closed_klines`` before generating signals.
        """
        data = await self._get(
            "/api/v3/klines",
            {"symbol": symbol, "interval": interval, "limit": limit},
        )
        return [
            {
                "time": k[0] / 1000.0,
                "open": float(k[1]),
                "high": float(k[2]),
                "low": float(k[3]),
                "close": float(k[4]),
                "volume": float(k[5]),
                "closeTime": k[6] / 1000.0,
            }
            for k in data  # type: ignore[union-attr]
        ]

    async def fetch_24h(self, symbol: str) -> dict:
        """GET /api/v3/ticker/24hr?symbol=... (raw Binance ticker object)."""
        return await self._get("/api/v3/ticker/24hr", {"symbol": symbol})  # type: ignore[return-value]

    async def fetch_24h_many(self, symbols: Sequence[str]) -> list[dict]:
        """GET /api/v3/ticker/24hr?symbols=[...] (JSON-array query form)."""
        q = json.dumps(list(symbols))
        data = await self._get("/api/v3/ticker/24hr", {"symbols": q})
        return data  # type: ignore[return-value]

    async def fetch_depth(self, symbol: str, limit: int = 20) -> dict:
        """GET /api/v3/depth?symbol=...&limit=... -> {bids, asks}."""
        data = await self._get("/api/v3/depth", {"symbol": symbol, "limit": limit})
        return {"bids": data["bids"], "asks": data["asks"]}  # type: ignore[index]

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None


# Shared singleton used across the API layer.
binance = BinanceClient()
