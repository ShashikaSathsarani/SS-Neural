# ML_Model

This folder holds the code used to build the BTCUSDT machine-learning dataset and future models.

## Step 1: Download raw Binance data

Run the downloader script to fetch raw 1-hour candles from Binance and save them to CSV.

```powershell
python .\ML_Model\fetch_binance_raw.py --symbol BTCUSDT --interval 1h --output data\raw\btcusdt_1h_raw.csv
```

Optional date range:

```powershell
python .\ML_Model\fetch_binance_raw.py --start 2022-01-01T00:00:00Z --end 2025-01-01T00:00:00Z
```

## Raw CSV contents

The raw file keeps Binance audit columns so the dataset can be traced back to the exchange response:

- timestamp
- open
- high
- low
- close
- volume
- close_time
- quote_volume
- trades
- taker_buy_volume
- taker_buy_quote
- ignore

## Next pipeline step

After the raw CSV exists, the next stage is:

1. clean the raw OHLCV data
2. compute the 15 ML features
3. create `UP / STEADY / DOWN` labels
4. split train/test by time order
5. train the classifier and regressor