import { useSyncExternalStore } from "react";
import { DEFAULT_PARAMS, type StrategyParams } from "./types";

/** Allowed range per setting; `int` = whole numbers only. */
export const PARAM_LIMITS: Record<
  keyof StrategyParams,
  { min: number; max: number; step: number; int: boolean }
> = {
  emaFast: { min: 2, max: 50, step: 1, int: true },
  emaSlow: { min: 5, max: 200, step: 1, int: true },
  rsiPeriod: { min: 2, max: 50, step: 1, int: true },
  atrPeriod: { min: 5, max: 50, step: 1, int: true },
  atrStopMult: { min: 0.5, max: 5, step: 0.1, int: false },
  rrRatio: { min: 1, max: 6, step: 0.25, int: false },
  rsiLower: { min: 5, max: 45, step: 1, int: false },
  rsiUpper: { min: 55, max: 95, step: 1, int: false },
  minConfidence: { min: 0, max: 100, step: 1, int: false },
};

/**
 * Problems with a set of settings, keyed by setting (empty = valid).
 * Checks each range plus the rules between settings.
 */
export function validateParams(
  p: StrategyParams,
): Partial<Record<keyof StrategyParams, string>> {
  const errors: Partial<Record<keyof StrategyParams, string>> = {};
  for (const key of Object.keys(PARAM_LIMITS) as (keyof StrategyParams)[]) {
    const v = p[key];
    const lim = PARAM_LIMITS[key];
    if (!Number.isFinite(v)) errors[key] = "Enter a number";
    else if (lim.int && !Number.isInteger(v)) errors[key] = "Whole numbers only";
    else if (v < lim.min || v > lim.max) errors[key] = `Between ${lim.min} and ${lim.max}`;
  }
  if (!errors.emaFast && !errors.emaSlow && p.emaFast >= p.emaSlow)
    errors.emaFast = "Must be smaller than EMA Slow";
  if (!errors.rsiLower && !errors.rsiUpper && p.rsiLower >= p.rsiUpper)
    errors.rsiLower = "Must be below the ceiling";
  return errors;
}

/**
 * Strategy parameters live in the frontend store and are forwarded to the
 * backend on every request (`api.ts` packs them into query strings). The
 * backend respects these overrides on the strategy endpoints. Params persist
 * to localStorage so reloading keeps the user's tuning.
 */
const STORAGE_KEY = "ssneural.strategyParams.v1";
const listeners = new Set<() => void>();
let state: StrategyParams = load();

function load(): StrategyParams {
  if (typeof window === "undefined") return DEFAULT_PARAMS;
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULT_PARAMS;
    return { ...DEFAULT_PARAMS, ...(JSON.parse(raw) as Partial<StrategyParams>) };
  } catch {
    return DEFAULT_PARAMS;
  }
}
function save() {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  } catch {
    /* ignore */
  }
}
function emit() {
  for (const l of listeners) l();
}
export function getStrategyParams(): StrategyParams {
  return state;
}
export function setStrategyParams(patch: Partial<StrategyParams>) {
  state = { ...state, ...patch };
  save();
  emit();
}
export function resetStrategyParams() {
  state = DEFAULT_PARAMS;
  save();
  emit();
}
function subscribe(cb: () => void) {
  listeners.add(cb);
  return () => {
    listeners.delete(cb);
  };
}
export function useStrategyParams(): StrategyParams {
  return useSyncExternalStore(subscribe, getStrategyParams, getStrategyParams);
}
