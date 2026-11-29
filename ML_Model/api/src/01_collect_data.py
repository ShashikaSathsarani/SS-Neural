
import time
from datetime import datetime, timezone

import pandas as pd
import requests
from pathlib import Path

# --------------------------------------
# CONFIGURATION
# --------------------------------------

BASE_URL = "https://api.binance.com/api/v3/klines"

SYMBOL = "BTCUSDT"
INTERVAL = "1h"

START_DATE = "2020-01-01"
END_DATE = "2026-10-26"  # Exclusive end date (UTC)

LIMIT = 1000

# Get the project root directory (parent of src)
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Save data in the data folder parallel to src
OUTPUT_FILE = PROJECT_ROOT / "data" / "raw" / "btc_usdt_1h_raw.csv"

OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)


# --------------------------------------
# CONVERT DATE TO MILLISECONDS
# --------------------------------------

def date_to_ms(date_string):
    dt = datetime.strptime(date_string, "%Y-%m-%d")
    dt = dt.replace(tzinfo=timezone.utc)

    return int(dt.timestamp() * 1000)


# --------------------------------------
# FETCH DATA FROM BINANCE
# --------------------------------------

def fetch_binance_data():

    start_time = date_to_ms(START_DATE)
    end_time = date_to_ms(END_DATE)

    # Do not request candles beyond the current time.
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    end_time = min(end_time, now_ms)

    all_data = []

    session = requests.Session()

    while start_time < end_time:

        params = {
            "symbol": SYMBOL,
            "interval": INTERVAL,
            "startTime": start_time,
            "endTime": end_time - 1,
            "limit": LIMIT
        }

        data = None

        for attempt in range(5):
            try:
                response = session.get(
                    BASE_URL,
                    params=params,
                    timeout=30
                )

                if response.status_code in (418, 429):
                    wait = int(
                        response.headers.get(
                            "Retry-After", "60"
                        )
                    )
                    print(f"Rate limited. Waiting {wait}s")
                    time.sleep(wait)
                    continue

                response.raise_for_status()
                data = response.json()

                if not isinstance(data, list):
                    raise ValueError(
                        f"Unexpected API response: {data}"
                    )

                break

            except (
                requests.RequestException,
                ValueError
            ) as error:

                print(f"Request failed: {error}")

                if attempt == 4:
                    raise

                time.sleep(min(2 ** attempt, 30))

        if not data:
            print("No more data returned.")
            break

        all_data.extend(data)

        last_open_time = int(data[-1][0])

        # Move to the next hour to avoid overlap.
        next_start = last_open_time + 3_600_000

        if next_start <= start_time:
            raise RuntimeError("Pagination did not advance.")

        start_time = next_start

        print(
            f"Downloaded {len(all_data)} candles",
            end="\r"
        )

        time.sleep(0.15)

    return all_data


# --------------------------------------
# SAVE RAW DATA
# --------------------------------------

def main():

    print("Downloading BTC/USDT hourly data...")

    data = fetch_binance_data()

    if not data:
        raise RuntimeError("No candles were downloaded.")

    columns = [
        "open_time",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "close_time",
        "quote_asset_volume",
        "number_of_trades",
        "taker_buy_base_volume",
        "taker_buy_quote_volume",
        "ignore"
    ]

    df = pd.DataFrame(data, columns=columns)

    df = df.drop_duplicates(subset=["open_time"])

    df = df.sort_values("open_time")

    df.to_csv(OUTPUT_FILE, index=False)

    print("\nDownload completed!")
    print("Total candles:", len(df))
    print("Saved to:", OUTPUT_FILE)


if __name__ == "__main__":
    main()
