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
  time: number; // open time of the signal candle (unix seconds)
  closeTime?: number | null; // when the trade is entered: that candle's close
  status?: LatestSignalStatus; // outcome so far (only on /api/signals "recent")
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

/** Where the latest signal's trade stands now (backend signal_status).
 *  `status` uses the same words as SignalStatus. */
export interface LatestSignalStatus {
  status: "OPEN" | "TARGET" | "STOP" | "TIMEOUT";
  exitPrice: number | null;
  exitTime: number | null;
  barsElapsed: number;
  maxBars: number;
  lastPrice: number | null;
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
  id?: number; // paper-bot trades (/api/trades) only
  interval?: string; // paper-bot trades only
  signal: Signal;
  status: SignalStatus;
  exitTime: number;
  exitPrice: number;
  outcome: "target" | "stop" | "timeout" | "open";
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
  trades: number; // all trades, open included
  closed: number; // TP + SL + expired
  open: number;
  tp: number;
  sl: number;
  expired: number;
  winRate: number; // % of CLOSED trades with R > 0
  totalR: number; // closed trades only
  avgR: number; // per closed trade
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

// Output of the LSTM direction model (ML_Model/api/api/predictor.py),
// served through the backend at /api/ml/predict.
export type MLDirection = "UP" | "DOWN";
export type MLSignal = "UP" | "DOWN" | "NO_SIGNAL";
export type MLRegime =
  | "Bull_LowVol"
  | "Bull_HighVol"
  | "Bear_LowVol"
  | "Bear_HighVol";

export interface MLPrediction {
  signal_candle_time: string; // ISO time of the closed candle used
  close_price: number;
  regime: MLRegime;
  prob_up: number; // 0..1
  prob_down: number; // 0..1
  prediction: MLDirection; // raw 0.5 cut-off
  signal: MLSignal; // after the confidence threshold
  confidence_label: string;
  above_threshold: boolean;
  confidence_threshold: number;
  vol_threshold: number;
  model_trained_on: string;
  model_window_start: string;
  model_window_end: string;
  server_time_utc: string;
  disclaimer: string;
}

export interface MLHealth {
  online: boolean;
  status: string;
  model_loaded: boolean;
  model_trained_on?: string;
  detail?: string;
}

// Live evaluation of the ML model (backend /api/ml/history, /api/ml/performance)
export interface MLHistoryItem {
  candle_time: number; // unix seconds, open time of the predicted-from candle
  candle_time_iso: string;
  close_price: number;
  prob_up: number;
  prediction: MLDirection;
  signal: MLSignal;
  regime: MLRegime | null;
  status: "PENDING" | "RESOLVED" | "EXPIRED";
  next_close: number | null;
  actual: MLDirection | null;
  correct: boolean | null;
}

export interface MLWindowStats {
  n: number;
  accuracy: number | null;
  accuracy_std_error: number | null;
  balanced_accuracy: number | null;
  actual_up_rate: number | null;
  baseline_always_up: number | null;
  baseline_majority: number | null;
  signals: {
    n: number;
    coverage: number | null;
    accuracy: number | null;
    balanced_accuracy: number | null;
  };
  brier_score: number | null;
  confusion: { tp: number; tn: number; fp: number; fn: number };
  calibration: {
    bucket: number;
    n: number;
    mean_prob_up: number;
    actual_up_rate: number;
  }[];
  by_regime: { regime: string; n: number; accuracy: number }[];
}

export type MLWindow = "24h" | "7d" | "30d" | "all_time";

export interface MLPerformance {
  windows: Record<MLWindow, MLWindowStats>;
  log: {
    pending: number;
    resolved_kept: number;
    expired_kept: number;
    summary_days: number;
    oldest_summary_day: string | null;
    logging_since: string | null;
    last_trim: {
      at: string;
      summarised_days: number;
      deleted_rows: number;
      deleted_summary_days: number;
    } | null;
  };
  retention: { detailed_days: number; summary_days: number };
  definition: string;
}
