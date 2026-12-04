import { useSyncExternalStore } from "react";

/**
 * Small per-browser preferences (Settings page). Stored in localStorage, so
 * each browser / person has their own. Reads and writes are wrapped in
 * try/catch: storage can be unavailable (private mode, blocked cookies).
 */
export interface AppPrefs {
  /** Pop-ups when the paper bot opens or closes a trade. */
  tradePopups: boolean;
}

const STORAGE_KEY = "ssneural.prefs.v1";
const DEFAULTS: AppPrefs = { tradePopups: true };
const listeners = new Set<() => void>();
let state: AppPrefs = load();

function load(): AppPrefs {
  if (typeof window === "undefined") return DEFAULTS;
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    return raw ? { ...DEFAULTS, ...(JSON.parse(raw) as Partial<AppPrefs>) } : DEFAULTS;
  } catch {
    return DEFAULTS;
  }
}

export function getPrefs(): AppPrefs {
  return state;
}

export function setPrefs(patch: Partial<AppPrefs>) {
  state = { ...state, ...patch };
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  } catch {
    /* not saved, but still applies until reload */
  }
  for (const l of listeners) l();
}

function subscribe(cb: () => void) {
  listeners.add(cb);
  return () => {
    listeners.delete(cb);
  };
}

export function usePrefs(): AppPrefs {
  return useSyncExternalStore(subscribe, getPrefs, getPrefs);
}
