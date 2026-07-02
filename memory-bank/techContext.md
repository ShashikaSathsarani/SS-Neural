# Tech Context — SS Neural

> Technologies, versions, dependencies, environment, and the fixed palette.

## Runtime
- **OS**: Windows (paths use `D:\PROJECTS\AI Trading Bot\...`)
- **Shell**: sh (git-bash style) — used for `npx`/`vite` commands
- **Node**: required for `npx vite` / `npx tsc`; project pins Vite 8
- **Bun**: supported by the project (`bun.lock`, `bunfig.toml`) but
  `bunx` is not available in this environment. Use `npx` instead.

## Tooling & scripts (`package.json`)
```json
{
  "scripts": {
    "dev": "vite dev",
    "build": "vite build",
    "build:dev": "vite build --mode development",
    "preview": "vite preview",
    "lint": "eslint .",
    "format": "prettier --write ."
  }
}
```

Validation commands that actually run in this environment:
- `npx tsc --noEmit` — typecheck (must pass after every change)
- `npx vite build` — production build (must pass after every change)
- `npx vite-node <file>.mjs` — for smoke-testing the engine against
  live Binance data without spinning up the dev server

## Build pipeline
- `vite.config.ts` uses `@lovable.dev/vite-tanstack-config` which
  bundles: `tanstackStart`, `viteReact`, `tailwindcss`, `tsConfigPaths`,
  `nitro` (Cloudflare target), `@` path alias, and React/TanStack
  dedupe. **DO NOT re-add these manually** — duplicate plugins break the
  build.
- The Lovable preset is a **dev/build dependency only**. Its runtime
  error reporter and component-tagger were removed from app code.

## Framework & libraries
- **TanStack Start** (SSR) + **TanStack Router** (file-based) +
  **TanStack React Query** (provider installed; not yet heavily used).
- **React 19**.
- **Tailwind CSS v4** (using `@theme inline` token mappings, custom
  `@utility` blocks, no `tailwind.config.js`).
- **lightweight-charts** v5 (TradingView) — uses `addSeries(...)`,
  `createSeriesMarkers(...)`, `createPriceLine(...)` — NOT the legacy
  `setMarkers` on the series.
- **recharts** v3 — bar/area/pie/radial charts in `cards.tsx` and the
  analytics page. Note recharts v3 toast formatter types are strict
  (`ValueType | undefined`); avoid `any` casts.
- **lucide-react** icons.
- **sonner** for toasts — already wrapped at
  `src/components/ui/sonner.tsx`, mounted at `<Toaster />` in
  `__root.tsx`.
- **axios** for Binance REST.
- **zod**, **react-hook-form**, **cmdk**, **vaul**, **embla**, etc. are
  present from the Lovable template but not yet used.

## Network
- Binance public REST base: `https://api.binance.com` (defined in
  `src/lib/binance.ts`). No API key required for market data.
- Binance geo-blocks in some regions. Users on `.us` would need
  `stream.binance.us` and a different symbol set — not yet handled.
- No WebSocket usage yet (filesystem grep for `wss` returns nothing).

## Project layout (the actually-populated parts)

```
src/
  components/
    Sidebar.tsx            # fixed left rail (sticky top-0), Analytics item added
    TopNav.tsx             # text wordmark (logo removed on user request)
    CandlestickCard.tsx    # lightweight-charts + EMA lines + signal markers + TP/SL price lines
    cards.tsx              # all dashboard widgets (one named export each)
    Logo.tsx               # <Logo> + <BrandMark> (logo only used in sidebar now)
    ui/sonner.tsx          # Toaster wrapper (already in template)
  hooks/
    use-mobile.tsx         # template helper
    use-backtest.ts        # single-symbol backtest hook
    use-outcomes.ts        # live outcome tracking + TP/SL toasts
    use-multibacktest.ts   # multi-symbol aggregator for /analytics
  lib/
    binance.ts             # REST client + polling hooks
    indicators.ts          # EMA, RSI, ATR, MACD, slope (pure)
    strategy.ts            # analyze() + backtest() + snapshot() + summarize()
    params-store.ts        # reactive strategy-param store (localStorage)
    error-capture.ts       # SSR crash capture for server.ts
    error-page.ts          # 500 HTML page
  routes/
    __root.tsx             # mounts <Toaster/>; logs errors via console.error
    index.tsx              # Dashboard
    signals.tsx            # signal history (real, multi-symbol)
    analytics.tsx          # NEW: full strategy accuracy summary
    portfolio.tsx          # backtest + outcomes per symbol
    settings.tsx           # strategy param controls + API key placeholders
  router.tsx, server.ts, start.ts, styles.css, routeTree.gen.ts
public/
  favicon.ico
  ss-neural-logo.jpg       # gold logo (served as /ss-neural-logo.jpg)
memory-bank/               # this folder
```

## The fixed palette (`src/styles.css`)
| Token | Value | Use |
|---|---|---|
| `--background` | `#0A0E1A` | page background |
| `--card` | `#111827` | card background |
| `--card-hover` | `#1A2236` | card hover state |
| `--sidebar` | `#0D1117` | sidebar background |
| `--primary` | `#C9A96E` | gold — primary accent |
| `--gold-light` | `#E8C99A` | light gold — highlights |
| `--foreground` | `#FFFFFF` | primary text |
| `--muted-foreground` | `#8892A4` | muted text |
| `--profit` | `#22C55E` | profit / buy / green |
| `--loss` | `#EF4444` | loss / sell / red |
| `--border` | `rgba(255,255,255,0.06)` | subtle card border |

Never re-introduce OKLCH approximations — these are the user's spec.

## Fonts
- Display: Space Grotesk (`font-display`)
- Body: Inter (`font-sans`, default)
- Mono: JetBrains Mono (`font-mono`, exposed as `font-mono-data` utility)

Loaded from Google Fonts in `__root.tsx` `<HeadContent>`.