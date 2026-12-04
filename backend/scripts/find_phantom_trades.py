"""Find (and optionally delete) "phantom" paper trades.

Before 2026-12-01 the paper-trade bot generated signals on the still-forming
candle. A cross could appear mid-candle, get saved as a trade, and then
vanish by the candle's close. Such trades never existed in the strategy's
real (closed-candle) signal list.

For every stored trade whose signal candle is still within Binance's last
1000 hourly candles, this script re-runs the strategy on closed candles and
checks for a matching signal (same candle, direction and entry price):

  * valid       - a matching closed-candle signal exists
  * phantom     - no signal on that candle at all
  * mismatched  - a signal exists on that candle but with a different
                  direction or entry price (the trade was saved from a
                  mid-candle price). After deleting it, the bot re-opens the
                  correct trade on its next cycle if the signal is among the
                  latest 5.
  * too old     - candle older than the 1000 candles fetched; can't check

Run from the backend folder with the backend's venv Python:

    python scripts\\find_phantom_trades.py            # report only
    python scripts\\find_phantom_trades.py --delete   # delete phantom + mismatched
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.services import strategy as strat  # noqa: E402
from app.services import trade_store  # noqa: E402
from app.services.binance import binance  # noqa: E402
from app.services.trade_manager import DEFAULT_INTERVAL  # noqa: E402

KLINES = 1000
PRICE_TOLERANCE = 1e-6  # relative


def _same_price(a: float, b: float) -> bool:
    return abs(a - b) <= PRICE_TOLERANCE * max(abs(a), abs(b), 1.0)


async def classify() -> dict[str, list]:
    result: dict[str, list] = {"valid": [], "phantom": [], "mismatched": [], "too old": []}
    trades = trade_store.get_all_trades(limit=100_000)
    by_symbol: dict[str, list] = {}
    for t in trades:
        by_symbol.setdefault(t.symbol, []).append(t)

    for symbol, sym_trades in sorted(by_symbol.items()):
        klines = await binance.fetch_klines(symbol, DEFAULT_INTERVAL, KLINES)
        closed = strat.closed_klines(klines)
        sigs = {s["time"]: s for s in strat.analyze(closed, symbol, strat.DEFAULT_PARAMS)}
        first = closed[0]["time"] if closed else float("inf")
        for t in sym_trades:
            if t.entry_time < first:
                result["too old"].append(t)
                continue
            sig = sigs.get(t.entry_time)
            if sig is None:
                result["phantom"].append(t)
            elif sig["direction"] != t.direction or not _same_price(sig["entry"], t.entry_price):
                result["mismatched"].append(t)
            else:
                result["valid"].append(t)
    return result


def _fmt(t) -> str:
    from datetime import datetime, timezone

    when = datetime.fromtimestamp(t.entry_time, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return f"#{t.id:<5} {t.symbol:<9} {t.direction:<4} {when}  entry {t.entry_price:<12g} {t.status}"


async def main_async(delete: bool) -> int:
    try:
        result = await classify()
    finally:
        await binance.close()

    for name in ("valid", "phantom", "mismatched", "too old"):
        print(f"{name:<11}: {len(result[name])}")
    bad = result["phantom"] + result["mismatched"]
    if bad:
        print("\nTrades not backed by a closed-candle signal:")
        for t in bad:
            print("  " + _fmt(t))
    if not delete:
        if bad:
            print("\nNothing deleted. Run again with --delete to remove them.")
        else:
            print("\nNo phantom trades found.")
        return 0
    n = trade_store.delete_trades([t.id for t in bad])
    print(f"\nDeleted {n} trade(s).")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="Find phantom paper trades.")
    p.add_argument("--delete", action="store_true", help="delete phantom and mismatched trades")
    args = p.parse_args()
    try:
        return asyncio.run(main_async(args.delete))
    except RuntimeError as exc:  # e.g. database not reachable
        print(exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
