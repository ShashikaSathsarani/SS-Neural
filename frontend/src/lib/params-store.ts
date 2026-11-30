import { useSyncExternalStore } from "react";
import { DEFAULT_PARAMS, type StrategyParams } from "./types";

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
