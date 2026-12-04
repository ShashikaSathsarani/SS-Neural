"""Paper-trading portfolio: the bot's REAL results, and how they compare with
a backtest of the same period.

Used by ``/api/portfolio`` (Portfolio page). Pure functions on the
``Trade.to_dict()`` shape (= the backtest trade shape), so they are easy to
test and reuse.

Account rules match the backtest exactly: $10,000 start, each trade risks 2%
of the balance at the moment it closes (P&L = balance x 2% x R), trades are
applied in the order they CLOSED. Open trades are not booked.
"""
from __future__ import annotations

from typing import Iterable

from .strategy import (
    DEFAULT_PARAMS,
    StrategyParams,
    analyze,
    backtest,
    equity_from_trades,
    summarize,
)

START_EQUITY = 10_000.0
RISK_PER_TRADE = 0.02
# Candles fetched per symbol for the live-vs-backtest comparison (Binance's
# max per request; 1000 x 1h = about 41 days) and how many of them are only
# indicator warm-up (signals before that are not compared).
COMPARE_CANDLES = 1000
WARMUP_CANDLES = 100


def account(trades: list[dict]) -> dict:
    """Balance, equity curve and closed-trade statistics of the bot."""
    eq = equity_from_trades(trades, START_EQUITY, RISK_PER_TRADE)
    balance = eq["equity"][-1]["equity"] if eq["equity"] else START_EQUITY
    return {
        "startEquity": START_EQUITY,
        "riskPerTrade": RISK_PER_TRADE,
        "balance": balance,
        "totalReturnPct": eq["totalReturnPct"],
        "maxDrawdownPct": eq["maxDrawdownPct"],
        "equity": eq["equity"],
        "summary": summarize({"trades": trades}),
    }


def _stats(trades: Iterable[dict]) -> dict:
    trades = list(trades)
    closed = [t for t in trades if t["status"] != "OPEN"]
    wins = sum(1 for t in closed if t["rMultiple"] > 0)
    return {
        "trades": len(trades),
        "open": len(trades) - len(closed),
        "closed": len(closed),
        "winRate": (wins / len(closed) * 100.0) if closed else None,
        "totalR": sum(t["rMultiple"] for t in closed),
    }


def _brief(t: dict) -> dict:
    return {
        "time": t["signal"]["time"],
        "closeTime": t["signal"].get("closeTime"),
        "direction": t["signal"]["direction"],
        "status": t["status"],
        "rMultiple": t["rMultiple"],
    }


def compare_symbol(
    symbol: str,
    live_trades: list[dict],
    klines: list[dict],
    window_start: float,
    params: StrategyParams = DEFAULT_PARAMS,
) -> dict:
    """Bot trades vs a backtest of the same closed candles, from ``window_start``.

    Trades are matched on the signal candle's open time (the bot's dedupe
    key). ``missed`` = backtest signals the bot never opened (e.g. it was
    offline); ``extra`` = bot trades the backtest does not produce (e.g.
    settings changed); ``outcomeMismatches`` = matched trades that both
    closed but with a different result.
    """
    bt_all = backtest(klines, analyze(klines, symbol, params))["trades"]
    bt = {t["signal"]["time"]: t for t in bt_all if t["signal"]["time"] >= window_start}
    live = {t["signal"]["time"]: t for t in live_trades if t["signal"]["time"] >= window_start}

    matched = sorted(set(bt) & set(live))
    missed = [_brief(bt[k]) for k in sorted(set(bt) - set(live))]
    extra = [_brief(live[k]) for k in sorted(set(live) - set(bt))]
    mismatches = []
    for k in matched:
        a, b = live[k], bt[k]
        if a["status"] != "OPEN" and b["status"] != "OPEN" and (
            a["status"] != b["status"] or abs(a["rMultiple"] - b["rMultiple"]) > 0.05
        ):
            mismatches.append(
                {
                    "time": k,
                    "direction": a["signal"]["direction"],
                    "live": {"status": a["status"], "rMultiple": a["rMultiple"]},
                    "backtest": {"status": b["status"], "rMultiple": b["rMultiple"]},
                }
            )
    return {
        "symbol": symbol,
        "backtest": _stats(bt.values()),
        "live": _stats(live.values()),
        "matched": len(matched),
        "missed": missed,
        "extra": extra,
        "outcomeMismatches": mismatches,
    }


def compare_total(rows: list[dict]) -> dict:
    """Add the per-symbol comparison rows into one total row."""
    def add(side: str) -> dict:
        trades = sum(r[side]["trades"] for r in rows)
        closed = sum(r[side]["closed"] for r in rows)
        wins = sum(
            (r[side]["winRate"] or 0.0) * r[side]["closed"] / 100.0 for r in rows
        )
        return {
            "trades": trades,
            "open": sum(r[side]["open"] for r in rows),
            "closed": closed,
            "winRate": (wins / closed * 100.0) if closed else None,
            "totalR": sum(r[side]["totalR"] for r in rows),
        }

    return {
        "symbol": "ALL",
        "backtest": add("backtest"),
        "live": add("live"),
        "matched": sum(r["matched"] for r in rows),
        "missed": sum(len(r["missed"]) for r in rows),
        "extra": sum(len(r["extra"]) for r in rows),
        "outcomeMismatches": sum(len(r["outcomeMismatches"]) for r in rows),
    }
