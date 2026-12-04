"""Outcomes routes — resolved vs open trades for a single symbol."""
from __future__ import annotations

import httpx
from fastapi import APIRouter, HTTPException, Query

from ..models.schemas import sanitize
from ..services.binance import binance
from ..services.strategy import analyze, backtest, closed_klines, params_from_query

router = APIRouter(prefix="/api/outcomes", tags=["outcomes"])


@router.get("")
async def get_outcomes(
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
    """`{trades, resolved, open}`.

    - ``resolved``: TARGET + STOP trades, reverse-ordered (most recent first).
    - ``open``: trades not yet decided (TIMEOUT / OPEN), chronological.
    - ``trades``: ``resolved`` (reversed) with ``open`` appended — ready to render.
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
    # Closed candles only: no signals from the still-forming candle
    closed = closed_klines(klines)
    sigs = analyze(closed, symbol, params)
    result = backtest(closed, sigs)
    trades = result["trades"]

    resolved = [t for t in trades if t["status"] in ("TARGET", "STOP")]
    resolved = list(reversed(resolved))
    open_ = [t for t in trades if t["status"] not in ("TARGET", "STOP")]
    return sanitize({"trades": resolved + open_, "resolved": resolved, "open": open_})
