"""Analytics routes — multi-symbol backtest + summary aggregation."""
from __future__ import annotations

from fastapi import APIRouter, Query

from ..models.schemas import sanitize
from ..services.binance import binance
from ..services.strategy import (
    analyze,
    backtest,
    closed_klines,
    equity_from_trades,
    params_from_query,
    summarize,
)

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("")
async def get_analytics(
    symbols: str,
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
    """`{summary, perSymbol, trades, portfolio}`.

    Runs the strategy + backtest per symbol, aggregates all trades into a
    single top-level ``summary`` (via :func:`summarize`) and returns per-symbol
    summaries plus the combined trade list. A failed symbol is reported inline
    as ``{symbol, summary:null, tradesCount:0, result:null, error:"..."}`` so
    one bad symbol never nukes the whole response.

    ``portfolio`` is ONE equity curve for all symbols together: every closed
    trade (TP, SL, expired) applied in exit-time order to a $10,000 account
    risking 2% per trade. Open trades are not included.
    """
    syms = [s.strip() for s in symbols.split(",") if s.strip()]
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
    per_symbol: list[dict] = []
    all_trades: list[dict] = []

    for sym in syms:
        try:
            klines = await binance.fetch_klines(sym, interval, limit)
        except Exception as exc:  # network / Binance error per symbol
            per_symbol.append(
                {
                    "symbol": sym,
                    "summary": None,
                    "tradesCount": 0,
                    "result": None,
                    "error": str(exc),
                }
            )
            continue

        # Closed candles only: no signals from the still-forming candle
        closed = closed_klines(klines)
        sigs = analyze(closed, sym, params)
        result = backtest(closed, sigs)
        per_symbol.append(
            {
                "symbol": sym,
                "summary": summarize(result),
                "tradesCount": len(result["trades"]),
                "result": {
                    "totalReturnPct": result["totalReturnPct"],
                    "sharpe": result["sharpe"],
                    "maxDrawdownPct": result["maxDrawdownPct"],
                    "winRate": result["winRate"],
                    "trades": len(result["trades"]),
                    "equity": result["equity"],
                },
            }
        )
        all_trades.extend(result["trades"])

    # Top-level summary across every symbol's trades (time/aggregation order
    # is the per-symbol concat order, matching how the frontend stacks them).
    agg_summary = summarize({"trades": all_trades})
    portfolio = equity_from_trades(all_trades)
    return sanitize(
        {
            "summary": agg_summary,
            "perSymbol": per_symbol,
            "trades": all_trades,
            "portfolio": portfolio,
        }
    )
