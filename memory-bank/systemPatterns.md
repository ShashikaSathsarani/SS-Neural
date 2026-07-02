# System Patterns — SS Neural

> Architectural decisions, recurring patterns, and conventions.

## High-level shape
- **SSR application**: TanStack Start (file-based router on TanStack
  Router). Routes in `src/routes/*` use `createFileRoute`. The app
  renders on the server then hydrates on the client.
- **Single reactive data layer**: market data + strategy params flow
  downward from hooks; UI components are thin presenters.
- **Pure strategy core**: `src/lib/strategy.ts` exposes `analyze`,
  `backtest`, `snapshot`, `summarize` — no React, no network. This
  makes the engine trivially testable and interchangeable.

## Data flow

```
Binance REST  ──►  useKlines / useTicker / useDepth / useMany24h (binance.ts)
                          │
                          ▼
                   analyze(klines, params)  ──►  Signal[]
                          │
                          ▼
                   backtest(klines, signals)  ──►  BacktestResult
                          │
                          ▼
                   summarize(result)  ──►  StrategySummary
                          │
                          ▼
                   UI components (cards, chart, pages)
```

`params` come from `src/lib/params-store.ts` — a tiny external store
built on `useSyncExternalStore` + `localStorage`. Editing params in
Settings re-runs every dependent `useMemo`.

## Key patterns

### 1. Polling hooks, not sockets (for now)
All live-data hooks follow the same shape:
- `useState` for the snapshot.
- `useEffect` that calls the fetcher once, then sets an interval.
- `alive` flag + cleanup to avoid setState after unmount.

```ts
useKlines(symbol, interval, intervalMs, limit)
useTicker(symbol, intervalMs)
useDepth(symbol, intervalMs)
useMany24h(symbols, intervalMs)
```

When we migrate to WebSocket, only these hook bodies change. Their
return shapes are stable so component-level edits stay minimal.

### 2. Pure engine, swappable analysis
`analyze(klines, symbol, params)` returns `Signal[]`. A future ML
strategy replaces the body; everything downstream consumes the
`Signal` shape unchanged.

### 3. Backtest doesn't pretend open trades are closed
`backtest()` walks each signal forward; if neither TP nor SL is hit
within `maxBars`, the trade remains `OPEN` at the current close — it
is NOT sold into the equity curve. This keeps the equity curve honest
about realized vs. unrealized performance.

### 4. Live outcome tracking with transition toasts
`useOutcomes(symbol, interval, limit)` keeps a `Map<signalTime,
status>` of the previous status for every signal. When a trade flips
`OPEN → TARGET` or `OPEN → STOP`, a `sonner` toast fires. First-run
resolutions don't spam — only live transitions do.

### 5. Single strategy-params store
`params-store.ts` exposes `useStrategyParams()` (subscribe) and
`setStrategyParams(patch)` / `resetStrategyParams()` (mutate). All
analysis/backtest hooks read it. We deliberately avoided react-query
for this — params are app state, not server cache.

### 6. Card composition
Dashboard pages are 12-column bento grids. Every card is one
`card-surface card-in` wrapper. New cards expose a single named export
from `src/components/cards.tsx` and accept `symbol` / callbacks as
props. We never inject global stores into the inner DOM — props only.

## Design conventions

### Color & styling
- Palette is pinned in `src/styles.css` `:root` — the exact hex codes
  from the brief. **Do not re-introduce OKLCH approximations.**
- Custom Tailwind utilities: `card-surface`, `card-hover`, `card-in`,
  `text-gold`, `text-gold-light`, `text-profit`, `text-loss`,
  `pulse-dot`, `font-mono-data`, `font-display`.
- Numbers in tables/sparklines use `font-mono-data` (JetBrains Mono).

### Filenames and exports
- Routes: `src/routes/<name>.tsx` exporting `Route` via
  `createFileRoute`.
- Hooks: `src/hooks/use-<thing>.ts`.
- Strategy/indicator pure code: `src/lib/*.ts` (no JSX, no React).
- Components: PascalCase named exports.

### Lovable scaffolding policy
- The `@lovable.dev/vite-tanstack-config` preset is the build/dev
  toolchain only — it does NOT ship to the runtime.
- Any Lovable-specific runtime helper (e.g. `reportLovableError`) must
  be removed. New error reporting uses plain `console.error`.
- The `.lovable` directory MUST NOT be linked from app code.