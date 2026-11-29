# SS Neural — Backend

FastAPI application for market data, the rule-based strategy, analytics,
persistent paper-trade tracking, conversion rates and the LSTM service proxy.
The backend runs on port `8000`; TensorFlow inference runs in a separate
service on port `8001`.

## Stack and layout

- Python 3.11+, FastAPI, uvicorn, httpx, websockets, pandas, numpy and Pydantic.
- `app/api/`: market, signals, analytics, outcomes, trades, converter and ML
  proxy routes.
- `app/services/`: Binance REST access, indicators, strategy, paper-trade
  manager/store and asynchronous ML proxy client.
- `app/ws/`: Binance combined-stream WebSocket relay.

The ML client calls `ML_API_URL` (default `http://localhost:8001`). The heavy
TensorFlow dependency belongs to `ML_Model/api`, not this application.

## Install and run

```powershell
cd backend
pip install -e .
uvicorn app.main:app --reload --port 8000
```

The app listens on `0.0.0.0:8000`. Interactive OpenAPI docs are available at
`http://localhost:8000/api/docs`.

Run the prediction service separately; see
[`../ML_Model/api/README.md`](../ML_Model/api/README.md). The dashboard and
other backend endpoints work when the predictor is offline, but ML prediction
requests report the offline status.

## REST contract

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/market/klines?symbol=BTCUSDT&interval=1h&limit=600` | OHLCV candles |
| GET | `/api/market/ticker?symbol=BTCUSDT` | One 24-hour ticker |
| GET | `/api/market/tickers?symbols=BTCUSDT,ETHUSDT` | Multiple tickers |
| GET | `/api/market/depth?symbol=BTCUSDT&limit=20` | Order-book depth |
| GET | `/api/signals?symbol=BTCUSDT&interval=1h&limit=600` | Signals, latest signal and snapshot |
| GET | `/api/analytics?symbols=BTCUSDT,ETHUSDT&interval=1h&limit=600` | Backtest summaries, per-symbol data and trades |
| GET | `/api/outcomes?symbol=BTCUSDT&interval=1h&limit=600` | Rolling-window open/resolved outcomes |
| GET | `/api/trades?symbol=BTCUSDT&limit=500` | Persistent paper-trade history |
| GET | `/api/trades/summary` | Persistent trade counts and win rate |
| GET | `/api/converter/rates` | Current fiat and crypto rates |
| GET | `/api/converter/currencies` | Supported currency codes |
| GET | `/api/ml/predict?refresh=false` | Cached next-hour BTC/USDT LSTM prediction |
| GET | `/api/ml/health` | Predictor reachability and model load status |
| GET | `/api/ml/model_info` | Loaded model and threshold metadata |

Strategy endpoints accept the dashboard's strategy parameters as query
parameters. A failed symbol in `/api/analytics` is returned inline with an
`error` field so that one failed request does not invalidate other symbols.

## Paper-trade manager

The FastAPI lifespan starts a background paper-trade manager. Every 60 seconds
it checks BTCUSDT, ETHUSDT, SOLUSDT and BNBUSDT using the default 1-hour
rule-based strategy, opens new signals and resolves tracked trades against
subsequent candles. Ambiguous same-candle stop/target hits are treated as a
stop; unresolved trades time out after 60 bars. Trade state is kept in SQLite
and exposed by `/api/trades`. This is simulated tracking, not exchange order
execution.

## ML proxy behavior

The backend forwards `/api/ml/predict`, `/api/ml/health` and
`/api/ml/model_info` to the standalone LSTM service. Prediction responses are
cached per UTC hour and concurrent requests are coalesced, avoiding repeated
Binance fetches and model inference for the same candle. A failed prediction
returns a clear HTTP error; health remains available with an `online: false`
response when the predictor cannot be reached.

The model is BTC/USDT 1-hour only and is informational. It is not blended into
the EMA/RSI/MACD strategy or used by the paper-trade manager. Its validation
balanced accuracy is about 53%, and its 55% confidence threshold is provisional.

## WebSocket contract

Connect to:

```text
ws://localhost:8000/ws?streams=kline:btcusdt:1h,ticker:btcusdt,depth:btcusdt:20
```

The backend relays Binance combined-stream events to clients in the shape
`{"stream":"kline|ticker|depth","symbol":"BTCUSDT","data":{...}}`. The upstream
payload is passed through; reconnect attempts use an increasing backoff.

## Tests

```powershell
cd backend
pytest
```
