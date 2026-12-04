"""Find (and optionally delete) backfilled paper trades.

Before 2026-12-01 the paper-trade bot also recorded old signals (the last 5
per coin, possibly days old) the moment it started, and resolved them
against past prices. Those trades were decided with hindsight; they are not
forward paper trades.

A trade counts as backfilled when it was saved (``created_at``) more than
the live window after its entry (the signal candle's close). The bot now
only opens trades inside that window (``trade_manager.LIVE_WINDOW_CANDLES``).

Run from the backend folder with the backend's venv Python:

    python scripts\\find_backfilled_trades.py            # report only
    python scripts\\find_backfilled_trades.py --delete   # delete them
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.services import trade_store  # noqa: E402
from app.services.strategy import INTERVAL_SECONDS  # noqa: E402
from app.services.trade_manager import LIVE_WINDOW_CANDLES  # noqa: E402

GRACE_S = 120  # allow for the bot's 60 s polling and clock jitter


def is_backfilled(t) -> bool:
    step = INTERVAL_SECONDS.get(t.interval or "1h", 3600)
    entry = t.entry_time + step  # trade entered at the signal candle's close
    return t.created_at - entry > LIVE_WINDOW_CANDLES * step + GRACE_S


def _fmt(t) -> str:
    def ts(x: float) -> str:
        return datetime.fromtimestamp(x, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    step = INTERVAL_SECONDS.get(t.interval or "1h", 3600)
    late_h = (t.created_at - (t.entry_time + step)) / 3600
    return (f"#{t.id:<5} {t.symbol:<9} {t.direction:<4} entered {ts(t.entry_time + step)}  "
            f"saved {ts(t.created_at)} ({late_h:.0f}h later)  {t.status}")


def main() -> int:
    p = argparse.ArgumentParser(description="Find backfilled paper trades.")
    p.add_argument("--delete", action="store_true", help="delete the backfilled trades")
    args = p.parse_args()
    try:
        trades = trade_store.get_all_trades(limit=100_000)
    except RuntimeError as exc:  # database not reachable
        print(exc)
        return 1

    backfilled = [t for t in trades if is_backfilled(t)]
    print(f"live trades      : {len(trades) - len(backfilled)}")
    print(f"backfilled trades: {len(backfilled)}")
    for t in backfilled:
        print("  " + _fmt(t))
    if not backfilled:
        return 0
    if not args.delete:
        print("\nNothing deleted. Run again with --delete to remove them.")
        return 0
    n = trade_store.delete_trades([t.id for t in backfilled])
    print(f"\nDeleted {n} backfilled trade(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
