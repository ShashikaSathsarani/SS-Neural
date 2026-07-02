# SS Neural — Backend

FastAPI backend for the **SS Neural** AI-trading dashboard. Ports the
TypeScript strategy engine from `../bot-strat-central/src/lib` to Python
*mathematically identically* and exposes the REST + WebSocket endpoints the
frontend consumes.

## Stack

- Python 3.11+
- FastAPI + uvicorn
- httpx (async Binance REST), websockets (upstream Binance relay)
- numpy / pandas (indicator math)
- pydantic v2 (request/response models)

## Layout

```
backend/
  pyproject.toml
  app/
    main.py            # FastAPI app, CORS, router registration, lifespan
    config.py          # Binance REST/WS URLs + CORS origins (env-overridable)
    models/schemas.py  # Pydantic v2 models + NaN/Inf -> null sanitizer
    api/
      market.py        # /api/market/{klines,ticker,tickers,depth}
      signals.py       # /api/signals
      analytics.py     # /api/analytics
      outcomes.py      # /api/outcomes
    services/
      binance.py       # async httpx REST client
      indicators.py    # ema, rsi (Wilder), atr (Wilder), macd, sma, slope
      strategy.py      # analyze, backtest, snapshot, summarize, DEFAULT_PARAMS
      ml.py            # placeholder for a future sklearn/torch model
    ws/broadcaster.py  # /ws relay (Binance combined stream -> frontend clients)
  tests/
    test_indicators.py
    test_strategy.py
```

## Install

```bash
cd backend
pip install -e .            # or: pip install fastapi uvicorn[standard] pandas numpy httpx websockets pydantic
```

## Run

```bash
uvicorn app.main:app --reload --port 8000
```

The app listens on `0.0.0.0:8000`. CORS allows `http://localhost:5173`
(Vite dev) and `http://localhost:3000` (Vite preview).

## Tests

```bash
pytest
```

## REST contract

| Method | Path | Returns |
| --- | --- | --- |
| GET | `/api/market/klines?symbol=BTCUSDT&interval=1h&limit=600` | `[{time,open,high,low,close,volume}]` (time in unix seconds) |
| GET | `/api/market/ticker?symbol=BTCUSDT` | `{symbol,lastPrice,priceChangePercent,highPrice,lowPrice,volume,quoteVolume}` |
| GET | `/api/market/tickers?symbols=BTCUSDT,ETHUSDT` | `[{symbol,...}]` |
| GET | `/api/market/depth?symbol=BTCUSDT&limit=20` | `{bids:[[price,qty]],asks:[[price,qty]]}` |
| GET | `/api/signals?symbol=BTCUSDT&interval=1h&limit=600` | `{signals,latest,snapshot,recent}` (recent = last 5 reversed) |
| GET | `/api/analytics?symbols=BTCUSDT,ETHUSDT,SOLUSDT,BNBUSDT,XRPUSDT&interval=1h&limit=600` | `{summary,perSymbol:[{symbol,summary,tradesCount,result:{totalReturnPct,equity}}],trades}` |
| GET | `/api/outcomes?symbol=BTCUSDT&interval=1h&limit=600` | `{trades,resolved,open}` |

A failed symbol in `/api/analytics` is reported inline as
`{symbol,summary:null,tradesCount:0,result:null,error:"..."}` so one bad
symbol never nukes the whole response.

## WebSocket contract

```
ws://localhost:8000/ws?streams=kline:btcusdt:1h,ticker:btcusdt,depth:btcusdt:20
```

The server opens one upstream Binance combined stream per distinct `streams`
query (refcounted across clients):

```
wss://stream.binance.com:9443/stream?streams=btcusdt@kline_1h/btcusdt@ticker/btcusdt@depth20@100ms
```

Every upstream message is relayed to all connected frontend clients as:

```json
{"stream": "kline" | "ticker" | "depth", "symbol": "BTCUSDT", "data": { ...binance payload... }}
```

The Binance `data` payload is passed through unchanged (kline `k` contains
`t`,`o`,`h`,`l`,`c`,`v`,`x`; the frontend normalizes). Reconnection uses a
1s -> 2s -> 5s -> 15s (cap) backoff.

## NaN / Infinity handling

JavaScript's `JSON.stringify` emits `null` for `NaN` / `Infinity`. The backend
mirrors this: `app.models.schemas.sanitize` recursively converts non-finite
floats to `None` before serialization, so the frontend's `Number.isNaN` /
null checks behave exactly as against the TS engine.

## Strategy math

Faithfully ported from `bot-strat-central/src/lib/indicators.ts` and
`strategy.ts` — see the docstrings in `app/services/indicators.py` and
`app/services/strategy.py`. `DEFAULT_PARAMS`, the EMA cross rules, the 2:1
ATR stop/target, the confidence blend, the backtest walk-forward logic and
the `summarize` statistics all match the reference engine.
