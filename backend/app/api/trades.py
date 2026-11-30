"""Trade history endpoints — backed by the persistent SQLite store.

Unlike /api/outcomes (which re-derives trades from a rolling backtest
window each call), these endpoints read from the trade_manager's
database. Trades accumulate permanently — closed trades never
disappear, even when they scroll past the 600-candle window.
"""

from __future__ import annotations

from fastapi import APIRouter, Query

from ..models.schemas import sanitize
from ..services import trade_store as store

router = APIRouter(prefix="/api/trades", tags=["trades"])


@router.get("")
async def get_trades(
    symbol: str | None = Query(None, description="Filter by symbol (optional)"),
    limit: int = Query(500, ge=1, le=5000),
):
    """All trades (open + closed) from the persistent store.

    Returns ``{open: [...], closed: [...], all: [...]}`` where each item
    is a :class:`~app.services.trade_store.Trade` serialised as a
    ``BacktestTrade``-shaped dict (signal + status + exit fields).

    If ``symbol`` is provided, only that symbol's trades are returned.
    """
    if symbol:
        trades = store.get_trades_for_symbol(symbol, limit)
    else:
        trades = store.get_all_trades(limit)

    open_trades = [t.to_dict() for t in trades if t.status == "OPEN"]
    closed_trades = [t.to_dict() for t in trades if t.status in ("TARGET", "STOP", "TIMEOUT")]
    # Closed trades are already sorted DESC by exit_time from the store;
    # open trades sorted DESC by entry_time.
    return sanitize(
        {
            "open": open_trades,
            "closed": closed_trades,
            "all": [t.to_dict() for t in trades],
            "totalCount": len(trades),
            "openCount": len(open_trades),
            "closedCount": len(closed_trades),
        }
    )


@router.get("/summary")
async def get_trades_summary():
    """Quick tally — counts for the dashboard's TradeOutcomes card."""
    all_trades = store.get_all_trades(5000)
    open_count = sum(1 for t in all_trades if t.status == "OPEN")
    wins = sum(1 for t in all_trades if t.status == "TARGET")
    losses = sum(1 for t in all_trades if t.status == "STOP")
    timeouts = sum(1 for t in all_trades if t.status == "TIMEOUT")
    return {
        "total": len(all_trades),
        "open": open_count,
        "wins": wins,
        "losses": losses,
        "timeouts": timeouts,
        "winRate": (wins / (wins + losses) * 100) if (wins + losses) > 0 else 0,
    }
