"""Paper bot status for the Settings page ("Paper bot" card).

Read-only: what the bot trades, with which settings, and whether its
background loop is alive (heartbeat from ``trade_manager.STATUS``).
"""
from __future__ import annotations

import time

from fastapi import APIRouter

from ..models.schemas import sanitize
from ..services import trade_manager as tm
from ..services import trade_store as store
from ..services.strategy import DEFAULT_PARAMS

router = APIRouter(prefix="/api/bot", tags=["bot"])


@router.get("/status")
async def bot_status():
    p = DEFAULT_PARAMS
    last = tm.STATUS["lastCheckAt"]
    return sanitize(
        {
            "mode": "paper",  # the bot cannot place real orders
            "running": tm._running,
            "symbols": tm.DEFAULT_SYMBOLS,
            "interval": tm.DEFAULT_INTERVAL,
            "pollSeconds": tm.POLL_SECONDS,
            "liveWindowCandles": tm.LIVE_WINDOW_CANDLES,
            "maxBars": 60,
            "params": {
                "emaFast": p.ema_fast,
                "emaSlow": p.ema_slow,
                "rsiPeriod": p.rsi_period,
                "atrPeriod": p.atr_period,
                "atrStopMult": p.atr_stop_mult,
                "rrRatio": p.rr_ratio,
                "rsiLower": p.rsi_lower,
                "rsiUpper": p.rsi_upper,
                "minConfidence": p.min_confidence,
            },
            "startedAt": tm.STATUS["startedAt"],
            "lastCheckAt": last,
            "lastCheckOk": tm.STATUS["lastCheckOk"],
            "lastError": tm.STATUS["lastError"],
            "lastErrorAt": tm.STATUS["lastErrorAt"],
            # No check for 3 poll intervals = the loop is stuck or stopped.
            "stale": last is None or time.time() - last > 3 * tm.POLL_SECONDS,
            "openTrades": len(store.get_open_trades()),
            "serverTime": time.time(),
        }
    )
