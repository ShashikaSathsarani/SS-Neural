"""Fetch raw BTCUSDT 1h candles from Binance and save them to CSV.

This script is the first step of the ML pipeline:
- call Binance public `/api/v3/klines`
- collect all available candles in the requested date range
- preserve the raw audit columns, including taker buy volume
- save the untouched dataset to `data/raw/btcusdt_1h_raw.csv`

The resulting CSV is the source-of-truth input for later cleaning,
feature engineering, label creation, and model training.
"""
from __future__ import annotations

import argparse
import csv
import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable
from urllib.parse import urlencode
from urllib.request import urlopen
from urllib.error import HTTPError, URLError


BINANCE_KLINES_URL = "https://api.binance.com/api/v3/klines"


@dataclass(frozen=True)
class RawKline:
    timestamp: int
    open: float
    high: float
    low: float
    close: float
    volume: float
    close_time: int
    quote_volume: float
    trades: int
    taker_buy_volume: float
    taker_buy_quote: float
    ignore: str


CSV_HEADERS = [
    "timestamp",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "close_time",
    "quote_volume",
    "trades",
    "taker_buy_volume",
    "taker_buy_quote",
    "ignore",
]


def _parse_datetime(value: str | None) -> int | None:
    if not value:
        return None
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp() * 1000)


def _year_month_iter(start_ms: int, end_ms: int) -> Iterable[tuple[int, int]]:
    current = datetime.fromtimestamp(start_ms / 1000, tz=timezone.utc)
    end = datetime.fromtimestamp(end_ms / 1000, tz=timezone.utc)
    year, month = current.year, current.month
    while (year, month) <= (end.year, end.month):
        yield year, month
        month += 1
        if month > 12:
            month = 1
            year += 1


def fetch_binance_klines(
    symbol: str = "BTCUSDT",
    interval: str = "1h",
    start_ms: int | None = None,
    end_ms: int | None = None,
    limit: int = 1000,
    pause_seconds: float = 0.25,
) -> list[RawKline]:
    """Fetch historical klines from Binance in forward chronological order."""
    end_ms = end_ms or int(time.time() * 1000)
    if start_ms is None:
        # Default to three years of history if no explicit range is provided.
        start_ms = end_ms - (3 * 365 * 24 * 60 * 60 * 1000)

    all_rows: list[RawKline] = []
    current = start_ms

    while current < end_ms:
        query = urlencode(
            {
                "symbol": symbol,
                "interval": interval,
                "startTime": current,
                "endTime": end_ms,
                "limit": limit,
            }
        )
        url = f"{BINANCE_KLINES_URL}?{query}"
        try:
            with urlopen(url, timeout=30) as response:
                candles = json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError) as exc:
            raise RuntimeError(f"Failed to fetch Binance klines: {exc}") from exc
        if not candles:
            break

        for candle in candles:
            all_rows.append(
                RawKline(
                    timestamp=int(candle[0]),
                    open=float(candle[1]),
                    high=float(candle[2]),
                    low=float(candle[3]),
                    close=float(candle[4]),
                    volume=float(candle[5]),
                    close_time=int(candle[6]),
                    quote_volume=float(candle[7]),
                    trades=int(candle[8]),
                    taker_buy_volume=float(candle[9]),
                    taker_buy_quote=float(candle[10]),
                    ignore=str(candle[11]),
                )
            )

        current = int(candles[-1][0]) + 1
        print(f"Fetched {len(all_rows):,} candles...")
        time.sleep(pause_seconds)

        if len(candles) < limit:
            break

    return all_rows


def save_to_csv(rows: list[RawKline], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_HEADERS)
        writer.writeheader()
        for row in rows:
            writer.writerow(row.__dict__)


def main() -> None:
    parser = argparse.ArgumentParser(description="Download raw Binance klines to CSV.")
    parser.add_argument("--symbol", default="BTCUSDT", help="Trading pair, e.g. BTCUSDT")
    parser.add_argument("--interval", default="1h", help="Binance interval, e.g. 1h")
    parser.add_argument("--start", default=None, help="ISO date/time, e.g. 2022-01-01T00:00:00Z")
    parser.add_argument("--end", default=None, help="ISO date/time, e.g. 2025-01-01T00:00:00Z")
    parser.add_argument("--output", default="data/raw/btcusdt_1h_raw.csv", help="CSV output path")
    parser.add_argument("--pause", type=float, default=0.25, help="Sleep between requests in seconds")
    args = parser.parse_args()

    start_ms = _parse_datetime(args.start)
    end_ms = _parse_datetime(args.end)
    rows = fetch_binance_klines(
        symbol=args.symbol,
        interval=args.interval,
        start_ms=start_ms,
        end_ms=end_ms,
        pause_seconds=args.pause,
    )

    output_path = Path(args.output)
    save_to_csv(rows, output_path)

    if rows:
        first = datetime.fromtimestamp(rows[0].timestamp / 1000, tz=timezone.utc)
        last = datetime.fromtimestamp(rows[-1].timestamp / 1000, tz=timezone.utc)
        print(f"Saved {len(rows):,} rows to {output_path}")
        print(f"Range: {first.isoformat()} -> {last.isoformat()}")
    else:
        print("No candles were downloaded.")


if __name__ == "__main__":
    main()