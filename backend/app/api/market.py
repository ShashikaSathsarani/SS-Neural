"""Market data routes — passthrough to Binance REST."""
from __future__ import annotations

import httpx
from fastapi import APIRouter, HTTPException, Query

from ..models.schemas import Depth, Kline, Ticker24h, sanitize
from ..services.binance import binance

router = APIRouter(prefix="/api/market", tags=["market"])


def _bad_gateway(exc: Exception) -> HTTPException:
    return HTTPException(status_code=502, detail=f"Binance error: {exc}")


@router.get("/klines", response_model=list[Kline])
async def get_klines(
    symbol: str,
    interval: str = Query("1h"),
    limit: int = Query(600, ge=1, le=1000),
):
    """`[{time,open,high,low,close,volume}, ...]` (time in unix seconds)."""
    try:
        return sanitize(await binance.fetch_klines(symbol, interval, limit))
    except httpx.HTTPError as exc:
        raise _bad_gateway(exc)


@router.get("/ticker", response_model=Ticker24h)
async def get_ticker(symbol: str):
    """`{symbol,lastPrice,priceChangePercent,highPrice,lowPrice,volume,quoteVolume}`."""
    try:
        return sanitize(await binance.fetch_24h(symbol))
    except httpx.HTTPError as exc:
        raise _bad_gateway(exc)


@router.get("/tickers", response_model=list[Ticker24h])
async def get_tickers(symbols: str):
    """`[{symbol,...}, ...]` for `symbols=BTCUSDT,ETHUSDT`."""
    syms = [s.strip() for s in symbols.split(",") if s.strip()]
    if not syms:
        return []
    try:
        return sanitize(await binance.fetch_24h_many(syms))
    except httpx.HTTPError as exc:
        raise _bad_gateway(exc)


@router.get("/depth", response_model=Depth)
async def get_depth(symbol: str, limit: int = Query(20, ge=1, le=1000)):
    """`{bids:[[price,qty],...], asks:[[price,qty],...]}`."""
    try:
        return sanitize(await binance.fetch_depth(symbol, limit))
    except httpx.HTTPError as exc:
        raise _bad_gateway(exc)
