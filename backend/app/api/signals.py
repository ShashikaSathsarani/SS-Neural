"""Signal routes — strategy analysis on live Binance klines."""
from __future__ import annotations

import httpx
from fastapi import APIRouter, HTTPException, Query

from ..models.schemas import sanitize
from ..services.binance import binance
from ..services.strategy import (
    analyze,
    closed_klines,
    params_from_query,
    signal_status,
    snapshot,
)

router = APIRouter(prefix="/api/signals", tags=["signals"])


@router.get("")
async def get_signals(
    symbol: str,
    interval: str = Query("1h"),
    limit: int = Query(600, ge=1, le=1000),
    emaFast: int | None = Query(default=None),
    emaSlow: int | None = Query(default=None),
    rsiPeriod: int | None = Query(default=None),
    atrPeriod: int | None = Query(default=None),
    atrStopMult: float | None = Query(default=None),
    rrRatio: float | None = Query(default=None),
    rsiLower: float | None = Query(default=None),
    rsiUpper: float | None = Query(default=None),
    minConfidence: float | None = Query(default=None),
):
    """`{signals, latest, snapshot, recent}`.

    - ``signals``: chronological list of all passing signals.
    - ``latest``: most recent signal or null.
    - ``snapshot``: indicator snapshot for the last candle or null.
    - ``recent``: last 5 signals, reversed (most recent first), each with a
      ``status`` (same shape as ``latestStatus``).
    - ``latestStatus``: where ``latest``'s trade stands now — OPEN / TARGET /
      STOP / TIMEOUT, bars elapsed, exit price/time, last price.
    - ``lastClosedTime``: open time of the newest finished candle used.

    Signals use **closed candles only** (no repainting); the snapshot and the
    status check include the forming candle because they describe "now".
    """
    try:
        klines = await binance.fetch_klines(symbol, interval, limit)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Binance error: {exc}")

    params = params_from_query(
        emaFast=emaFast,
        emaSlow=emaSlow,
        rsiPeriod=rsiPeriod,
        atrPeriod=atrPeriod,
        atrStopMult=atrStopMult,
        rrRatio=rrRatio,
        rsiLower=rsiLower,
        rsiUpper=rsiUpper,
        minConfidence=minConfidence,
    )
    closed = closed_klines(klines)
    sigs = analyze(closed, symbol, params)
    snap = snapshot(klines, params)
    latest = sigs[-1] if sigs else None
    recent = [{**s, "status": signal_status(klines, s)} for s in reversed(sigs[-5:])]
    latest_status = signal_status(klines, latest) if latest else None
    return sanitize(
        {
            "signals": sigs,
            "latest": latest,
            "latestStatus": latest_status,
            "snapshot": snap,
            "recent": recent,
            "lastClosedTime": closed[-1]["time"] if closed else None,
        }
    )
