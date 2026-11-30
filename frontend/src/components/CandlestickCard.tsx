import { useEffect, useRef, useState } from "react";
import {
  createChart,
  CandlestickSeries,
  HistogramSeries,
  LineSeries,
  LineStyle,
  createSeriesMarkers,
  type IChartApi,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  type SeriesMarker,
  type Time,
  type IPriceLine,
} from "lightweight-charts";
import { useSignals } from "@/lib/api";
import { useKlineStream } from "@/lib/ws";
import { useStrategyParams } from "@/lib/params-store";
import { ema } from "@/lib/chart-indicators";

const INTERVALS = ["1m", "5m", "15m", "1h", "4h", "1d"] as const;
const SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT"] as const;

export function CandlestickCard({
  symbol,
  onSymbolChange,
}: {
  symbol: string;
  onSymbolChange: (s: string) => void;
}) {
  const [interval, setInterval] = useState<string>("1h");
  const { klines: data, loading } = useKlineStream(symbol, interval, 600);
  const params = useStrategyParams();
  const signalsResp = useSignals(symbol, interval, params, 600);
  const signals = signalsResp.data?.signals ?? [];

  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const volRef = useRef<ISeriesApi<"Histogram"> | null>(null);
  const emaFastRef = useRef<ISeriesApi<"Line"> | null>(null);
  const emaSlowRef = useRef<ISeriesApi<"Line"> | null>(null);
  const markersRef = useRef<ISeriesMarkersPluginApi<Time> | null>(null);
  const priceLinesRef = useRef<IPriceLine[]>([]);
  const lastFittedRef = useRef<{ symbol: string; interval: string } | null>(
    null,
  );

  useEffect(() => {
    if (!containerRef.current) return;
    const chart = createChart(containerRef.current, {
      layout: {
        background: { color: "transparent" },
        textColor: "#8892A4",
        fontFamily: "JetBrains Mono",
      },
      grid: {
        vertLines: { color: "rgba(255,255,255,0.04)" },
        horzLines: { color: "rgba(255,255,255,0.04)" },
      },
      crosshair: { mode: 1 },
      handleScroll: {
        vertTouchDrag: true,
        horzTouchDrag: true,
        pressedMouseMove: true,
      },
      handleScale: {
        axisPressedMouseMove: true,
        pinch: true,
        mouseWheel: true,
      },
      rightPriceScale: { borderColor: "rgba(255,255,255,0.06)" },
      timeScale: {
        borderColor: "rgba(255,255,255,0.06)",
        timeVisible: true,
        secondsVisible: false,
      },
      width: containerRef.current.clientWidth,
      height: 380,
    });
    const candle = chart.addSeries(CandlestickSeries, {
      upColor: "#22C55E",
      downColor: "#EF4444",
      borderUpColor: "#22C55E",
      borderDownColor: "#EF4444",
      wickUpColor: "#22C55E",
      wickDownColor: "#EF4444",
    });
    const vol = chart.addSeries(HistogramSeries, {
      priceFormat: { type: "volume" },
      priceScaleId: "",
      color: "#C9A96E55",
    });
    vol.priceScale().applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });
    const emaFast = chart.addSeries(LineSeries, {
      color: "#E8C99A",
      lineWidth: 2,
      priceLineVisible: false,
      lastValueVisible: false,
    });
    const emaSlow = chart.addSeries(LineSeries, {
      color: "#C9A96E",
      lineWidth: 2,
      lineStyle: LineStyle.Dashed,
      priceLineVisible: false,
      lastValueVisible: false,
    });

    chartRef.current = chart;
    candleRef.current = candle;
    volRef.current = vol;
    emaFastRef.current = emaFast;
    emaSlowRef.current = emaSlow;

    const ro = new ResizeObserver(() => {
      if (containerRef.current)
        chart.applyOptions({ width: containerRef.current.clientWidth });
    });
    ro.observe(containerRef.current);
    return () => {
      ro.disconnect();
      chart.remove();
      chartRef.current = null;
    };
  }, []);

  useEffect(() => {
    if (
      !data ||
      !candleRef.current ||
      !volRef.current ||
      !emaFastRef.current ||
      !emaSlowRef.current
    )
      return;
    const candles = data.map((k) => ({
      time: k.time as Time,
      open: k.open,
      high: k.high,
      low: k.low,
      close: k.close,
    }));
    candleRef.current.setData(candles);
    volRef.current.setData(
      data.map((k) => ({
        time: k.time as Time,
        value: k.volume,
        color:
          k.close >= k.open ? "rgba(34,197,94,0.35)" : "rgba(239,68,68,0.35)",
      })),
    );
    const closes = data.map((k) => k.close);
    const fast = ema(closes, params.emaFast);
    const slow = ema(closes, params.emaSlow);
    emaFastRef.current.setData(
      data
        .map((k, i) => ({ time: k.time as Time, value: fast[i] }))
        .filter((p) => !Number.isNaN(p.value)),
    );
    emaSlowRef.current.setData(
      data
        .map((k, i) => ({ time: k.time as Time, value: slow[i] }))
        .filter((p) => !Number.isNaN(p.value)),
    );

    for (const pl of priceLinesRef.current)
      candleRef.current?.removePriceLine(pl);
    priceLinesRef.current = [];

    const markers: SeriesMarker<Time>[] = signals.slice(-40).map((s) => ({
      time: s.time as Time,
      position: s.direction === "BUY" ? "belowBar" : "aboveBar",
      color: s.direction === "BUY" ? "#22C55E" : "#EF4444",
      shape: s.direction === "BUY" ? "arrowUp" : "arrowDown",
      text: `${s.direction} ${s.confidence}%`,
    }));
    if (!markersRef.current) {
      markersRef.current = createSeriesMarkers(candleRef.current, markers);
    } else {
      markersRef.current.setMarkers(markers);
    }

    const latest = signals[signals.length - 1];
    if (latest && candleRef.current) {
      priceLinesRef.current.push(
        candleRef.current.createPriceLine({
          price: latest.entry,
          color: "#C9A96E",
          lineWidth: 2,
          lineStyle: LineStyle.Solid,
          axisLabelVisible: true,
          title: `Entry ${latest.direction}`,
        }),
        candleRef.current.createPriceLine({
          price: latest.target,
          color: "#22C55E",
          lineWidth: 1,
          lineStyle: LineStyle.Dashed,
          axisLabelVisible: true,
          title: "TP",
        }),
        candleRef.current.createPriceLine({
          price: latest.stop,
          color: "#EF4444",
          lineWidth: 1,
          lineStyle: LineStyle.Dashed,
          axisLabelVisible: true,
          title: "SL",
        }),
      );
    }

    // Only fit content when symbol or interval has changed
    const shouldFit =
      !lastFittedRef.current ||
      lastFittedRef.current.symbol !== symbol ||
      lastFittedRef.current.interval !== interval;

    if (shouldFit && data.length > 0) {
      chartRef.current?.timeScale().fitContent();
      lastFittedRef.current = { symbol, interval };
    }
  }, [data, signals, params.emaFast, params.emaSlow, symbol, interval]);

  return (
    <div className="card-surface card-in flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          {SYMBOLS.map((s) => (
            <button
              key={s}
              onClick={() => onSymbolChange(s)}
              className={`rounded-lg px-2.5 py-1 text-xs font-medium transition ${
                symbol === s
                  ? "bg-gold/15 text-gold"
                  : "text-muted-foreground hover:bg-white/5"
              }`}
            >
              {s.replace("USDT", "/USDT")}
            </button>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <div className="hidden items-center gap-3 text-[10px] uppercase tracking-wider text-muted-foreground sm:flex">
            <span className="flex items-center gap-1.5">
              <span className="h-0.5 w-4 bg-gold-light" />
              EMA{params.emaFast}
            </span>
            <span className="flex items-center gap-1.5">
              <span
                className="h-0.5 w-4 bg-gold"
                style={{
                  backgroundImage:
                    "linear-gradient(90deg,#C9A96E 50%,transparent 50%)",
                  backgroundSize: "6px 1px",
                }}
              />
              EMA{params.emaSlow}
            </span>
          </div>
          <div className="flex items-center gap-1 rounded-lg border bg-background/40 p-1">
            {INTERVALS.map((iv) => (
              <button
                key={iv}
                onClick={() => setInterval(iv)}
                className={`rounded-md px-2 py-1 text-xs font-medium transition ${
                  interval === iv
                    ? "bg-gold text-primary-foreground"
                    : "text-muted-foreground hover:text-white"
                }`}
              >
                {iv}
              </button>
            ))}
          </div>
        </div>
      </div>
      <div className="relative">
        <div ref={containerRef} className="w-full" style={{ height: 380 }} />
        {loading && (
          <div className="pointer-events-none absolute inset-0 grid place-items-center rounded-xl bg-card/60 text-sm text-muted-foreground">
            Loading candles…
          </div>
        )}
      </div>
    </div>
  );
}
