/**
 * Tiny chart-only EMA helper. This is NOT strategy logic — the strategy
 * engine lives in the Python backend. We only need EMA to draw the visual
 * EMA12/EMA26 overlays on the candlestick chart, so this is a 15-line
 * display utility, not duplicate decision code.
 */
export function ema(values: number[], period: number): number[] {
  const out: number[] = new Array(values.length).fill(NaN);
  if (values.length < period) return out;
  const k = 2 / (period + 1);
  let sum = 0;
  for (let i = 0; i < period; i++) sum += values[i];
  let prev = sum / period;
  out[period - 1] = prev;
  for (let i = period; i < values.length; i++) {
    prev = values[i] * k + prev * (1 - k);
    out[i] = prev;
  }
  return out;
}
