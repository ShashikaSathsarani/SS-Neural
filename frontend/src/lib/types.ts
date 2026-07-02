// Shared types — mirror of backend/models/schemas.py. The backend serves
// JSON with these exact field names, so components written for the old
// TanStack Start app continue to work without reshape.

export interface Ticker24h {
  symbol: string;
  lastPrice: string;
  priceChangePercent: string;
  highPrice: string;
  lowPrice: string;
  volume: string;
  quoteVolume: string;
}

export interface Kline {
  time: number; // unix seconds
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export type Direction = "BUY" | "SELL" | "FLAT";

export interface Signal {
  time: number;
  symbol: string;
  direction: Direction;
  entry: number;
  stop: number;
  target: number;
  confidence: number;
  atr: number;
  rsi: number;
  emaFast: number;
  emaSlow: number;
}

export interface StrategyParams {
  emaFast: number;
  emaSlow: number;
  rsiPeriod: number;
  atrPeriod: number;
  atrStopMult: number;
  rrRatio: number;
  rsiLower: number;
  rsiUpper: number;
  minConfidence: number;
}

export const DEFAULT_PARAMS: StrategyParams = {
  emaFast: 12,
  emaSlow: 26,
  rsiPeriod: 14,
  atrPeriod: 14,
  atrStopMult: 1.5,
  rrRatio: 2,
  rsiLower: 30,
  rsiUpper: 70,
  minConfidence: 55,
};

export type SignalStatus = "OPEN" | "TARGET" | "STOP" | "TIMEOUT";

export interface BacktestTrade {
  signal: Signal;
  status: SignalStatus;
  exitTime: number;
  exitPrice: number;
  outcome: "target" | "stop" | "timeout";
  pnlPct: number;
  rMultiple: number;
}

export interface BacktestResult {
  trades: BacktestTrade[];
  wins: number;
  losses: number;
  winRate: number;
  totalReturnPct: number;
  sharpe: number;
  maxDrawdownPct: number;
  equity: { time: number; equity: number }[];
}

export interface RBucket {
  bucket: string;
  count: number;
}
export interface ConfidenceBand {
  band: string;
  trades: number;
  winRate: number;
  avgR: number;
}
export interface PerSymbolStat {
  symbol: string;
  trades: number;
  winRate: number;
  totalR: number;
  avgR: number;
}

export interface StrategySummary {
  trades: number;
  open: number;
  closed: number;
  wins: number;
  losses: number;
  timeouts: number;
  winRate: number;
  winRateAll: number;
  profitFactor: number | null;
  expectancyR: number;
  avgWinR: number;
  avgLossR: number;
  avgTradeR: number;
  bestTradeR: number;
  worstTradeR: number;
  maxWinStreak: number;
  maxLossStreak: number;
  outcomeCounts: Record<SignalStatus, number>;
  rBuckets: RBucket[];
  confidenceBands: ConfidenceBand[];
  perSymbol: PerSymbolStat[];
}

export interface Snapshot {
  emaFast: number;
  emaSlow: number;
  trend: "UP" | "DOWN" | "FLAT";
  rsi: number;
  atr: number;
  macdHist: number;
  price: number;
}
