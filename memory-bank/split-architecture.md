# Split Architecture — SS Neural

> **Major refactor (2026-07-02):** the app was split into a separate
> Python backend and a React SPA frontend. The old TanStack Start SSR app
> in `bot-strat-central/` is kept untouched as a backup; delete it once
> the new split has equal or better parity.

## Why split
The user wants a **clear backend** because this is an ML project — the
rule-based EMA/RSI/MACD engine is the *initial* strategy, but the real
goal is to drop in sklearn/torch models later. Mixing the engine with
SSR React routing made the boundary fuzzy and made real-time
WebSockets + signed trading + ML training awkward.

## New layout (repo root: `D:\PROJECTS\AI Trading Bot`)

```
frontend/                # React 19 + Vite SPA (TanStack Router in memory/history mode)
  package.json
  vite.config.ts         # proxies /api + /ws -> http://localhost:8000 in dev
  index.html
  src/
    components/          # Sidebar, TopNav, CandlestickChart, cards, Logo
    hooks/               # use-mobile
    lib/                 # api.ts (REST + WS hooks), params-store, types, utils, chart-indicators
    routes/              # index, signals, analytics, portfolio, settings (file-based)
    main.tsx, styles.css
  public/                # ss-neural-logo.jpg, favicon *.png

backend/                 # FastAPI + pandas/numpy — strategy engine & data live here
  pyproject.toml
  app/
    main.py              # FastAPI app, CORS (5173 + 3000), router registration, lifespan
    config.py            # BINANCE_REST, CORS origins
    api/                 # market.py, signals.py, analytics.py, outcomes.py (REST)
    services/            # binance.py (httpx), indicators.py, strategy.py (port), ml.py (placeholder)
    models/              # schemas.py (Pydantic v2)
    ws/                  # broadcaster.py — /ws relay to upstream combined Binance stream
  tests/                 # test_indicators.py, test_strategy.py (pytest: 12 pass)
  .venv/                 # created by user via `python -m venv .venv`

bot-strat-central/       # legacy Lovable/SSR app — backup, untouched, delete later
memory-bank/             # moved to repo root; updated for the split
README.md                # repo root README explaining both halves + strategy + run steps
```

## The API contract (frontend ← backend)
| Method | Path | Returns |
|---|---|---|
| GET | `/api/market/klines` | `Kline[]` (time in unix seconds) |
| GET | `/api/market/ticker` | `Ticker24h` |
| GET | `/api/market/tickers` | `Ticker24h[]` |
| GET | `/api/market/depth` | `{bids, asks}` |
| GET | `/api/signals` | `{signals, latest, snapshot, recent}` |
| GET | `/api/analytics` | `{summary, perSymbol:[{symbol, summary, tradesCount, result:{totalReturnPct, sharpe, maxDrawdownPct, winRate, trades, equity}}], trades:BacktestTrade[]}` |
| GET | `/api/outcomes` | `{trades, resolved, open}` |
| WS  | `/ws?streams=...` | relays Binance upstream kline/ticker/depth frames |

StrategyParams overrides are sent as query params (emaFast, emaSlow,
rsiPeriod, atrPeriod, atrStopMult, rrRatio, rsiLower, rsiUpper,
minConfidence) on the three strategy endpoints. The backend's
`params_from_query()` falls back to DEFAULT_PARAMS for any missing.

## Type contract — pin alignment
Frontend TS (`frontend/src/lib/types.ts`) ↔ Backend Pydantic
(`backend/app/models/schemas.py`). Backend serialises NaN → null via a
`sanitize()` helper so the frontend's `Number.isNaN` checks (and JSON
parsing) keep working the way they did in the TS engine.

## What stayed identical
- All UI components, palette, hero, sidebar, logo placement, toast layer,
  TradeOutcomes feed.
- All Recharts visualisations on `/analytics` (they consume the same
  `BacktestTrade[]` and `StrategySummary` shapes).
- The candlestick chart + EMA overlays + signal markers + TP/SL price
  lines (EMA computed locally in `lib/chart-indicators.ts` — display
  utility only, NOT strategy logic; the strategy is backend-only).
- The 5 routes and pathnames (/, /signals, /analytics, /portfolio,
  /settings).
- The strategy *scheme* (rules, R:R, ATR multipliers) — only the
  implementation language changed from TS → Python pandas/numpy.
- Backend: 12 pytest tests pass; math parity confirmed against the
  legacy TS engine on synthetic + live BTC/1h data.

## What changed behaviorally
- Dropping SSR: entry is `index.html` + `main.tsx`; no `__root.tsx` shell.
- **Chart, ticker, and order book are real-time** via the backend WS
  relay (`/ws`). `frontend/src/lib/ws.ts` exposes `useKlineStream`,
  `useTickerStream`, `useDepthStream`, `useManyTickerStream`. Each seeds
  from REST on mount (immediate paint), then switches to WS updates
  (kline forming candle updates live; ticker ~1/sec; depth every 100ms).
  Strategy analytics and outcomes still poll REST (60-90s) since they
  are backtest recomputations, not tick data.
- The Settings strategy-param store still lives on the frontend
  (`params-store.ts`, localStorage key `ssneural.strategyParams.v1`) and
  is forwarded as query params to the backend, which honours overrides.

## Validation done this session
- Frontend: `npx tsc --noEmit` clean; `npx vite build` → built (single
  ~979 kB JS bundle, ~33 kB CSS).
- Backend: 12 pytest tests pass; OpenAPI registers all 7 REST endpoints
  + `/ws` APIWebSocketRoute; backtest maths parity verified against the
  legacy TS engine on synthetic and live BTC/1h data.

## Next-step candidates
- Wire `/ws` relay into the chart/ticker/depth hooks (replace polling).
- Live order execution (signed Binance REST, HMAC SHA256, order-manager,
  wire the Settings "Auto-execute" toggle + API keys).
- Replace `services/ml.py` placeholder with an actual trained model —
  `predict()` is the plug point.
- Replace illustrative `StrategiesCard` / `RadialActivityCard` with real
  per-strategy stats once a second strategy is added.
- Generate TS types from `openapi.json` (optional, prevents drift).
- Delete `bot-strat-central/` once parity is verified live.