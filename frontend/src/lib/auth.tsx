import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { toast } from "sonner";

/**
 * Sign-in state for the whole app.
 *
 * The session itself is an httpOnly cookie set by the backend
 * (POST /api/auth/login). This code never sees the token: the browser sends
 * the cookie automatically with every /api request and the /ws WebSocket.
 * We only ask the backend who is signed in (/api/auth/me).
 *
 * Accounts only control access — every signed-in user sees the same data.
 */

export interface AuthUser {
  id: number;
  email: string;
  displayName: string;
  createdAt: string;
  lastLoginAt: string | null;
}

type Status = "loading" | "signedOut" | "signedIn";

interface AuthContextValue {
  status: Status;
  user: AuthUser | null;
  signupEnabled: boolean;
  login: (email: string, password: string) => Promise<void>;
  signup: (input: {
    email: string;
    password: string;
    displayName: string;
    inviteCode: string;
  }) => Promise<void>;
  logout: () => Promise<void>;
  /** Change the signed-in user's password; this browser stays signed in. */
  changePassword: (currentPassword: string, newPassword: string) => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

const UNAUTHORIZED_EVENT = "ssn:unauthorized";

const API_BASE =
  (import.meta as unknown as { env: Record<string, string> }).env
    ?.VITE_API_BASE ?? "";

/**
 * Any /api response with 401 (session expired, password changed, account
 * disabled) sends the user back to the login screen — including components
 * that call fetch() directly rather than through api.ts.
 */
let interceptorInstalled = false;
function installUnauthorizedInterceptor() {
  if (interceptorInstalled || typeof window === "undefined") return;
  interceptorInstalled = true;
  const originalFetch = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const res = await originalFetch(input, init);
    if (res.status === 401) {
      const url =
        typeof input === "string"
          ? input
          : input instanceof URL
            ? input.href
            : input.url;
      if (url.includes("/api/") && !url.includes("/api/auth/")) {
        window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
      }
    }
    return res;
  };
}

async function authRequest<T>(
  method: "GET" | "POST",
  path: string,
  body?: unknown,
): Promise<{ ok: boolean; status: number; data: T | null; error: string }> {
  const r = await fetch(`${API_BASE}${path}`, {
    method,
    credentials: "same-origin",
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  let data: unknown = null;
  try {
    data = await r.json();
  } catch {
    /* empty body */
  }
  const detail =
    data && typeof (data as { detail?: unknown }).detail === "string"
      ? (data as { detail: string }).detail
      : "";
  return {
    ok: r.ok,
    status: r.status,
    data: r.ok ? (data as T) : null,
    error: detail || `Request failed (${r.status})`,
  };
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<Status>("loading");
  const [user, setUser] = useState<AuthUser | null>(null);
  const [signupEnabled, setSignupEnabled] = useState(false);
  const statusRef = useRef<Status>("loading");
  statusRef.current = status;

  useEffect(() => {
    installUnauthorizedInterceptor();
    let alive = true;
    (async () => {
      try {
        const [cfg, me] = await Promise.all([
          authRequest<{ signupEnabled: boolean }>("GET", "/api/auth/config"),
          authRequest<{ user: AuthUser }>("GET", "/api/auth/me"),
        ]);
        if (!alive) return;
        setSignupEnabled(Boolean(cfg.data?.signupEnabled));
        if (me.ok && me.data) {
          setUser(me.data.user);
          setStatus("signedIn");
        } else {
          setStatus("signedOut");
        }
      } catch {
        if (alive) setStatus("signedOut"); // backend unreachable: show login
      }
    })();

    const onUnauthorized = () => {
      if (statusRef.current === "signedIn") {
        toast.error("Your session has ended. Please sign in again.");
      }
      setUser(null);
      setStatus("signedOut");
    };
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
    return () => {
      alive = false;
      window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
    };
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const r = await authRequest<{ user: AuthUser }>("POST", "/api/auth/login", {
      email,
      password,
    });
    if (!r.ok || !r.data) throw new Error(r.error);
    setUser(r.data.user);
    setStatus("signedIn");
  }, []);

  const signup = useCallback(
    async (input: {
      email: string;
      password: string;
      displayName: string;
      inviteCode: string;
    }) => {
      const r = await authRequest<{ user: AuthUser }>("POST", "/api/auth/signup", {
        email: input.email,
        password: input.password,
        display_name: input.displayName,
        invite_code: input.inviteCode,
      });
      if (!r.ok || !r.data) throw new Error(r.error);
      setUser(r.data.user);
      setStatus("signedIn");
    },
    [],
  );

  const logout = useCallback(async () => {
    try {
      await authRequest("POST", "/api/auth/logout");
    } finally {
      setUser(null);
      setStatus("signedOut");
    }
  }, []);

  const changePassword = useCallback(
    async (currentPassword: string, newPassword: string) => {
      const r = await authRequest<{ user: AuthUser }>("POST", "/api/auth/password", {
        current_password: currentPassword,
        new_password: newPassword,
      });
      if (!r.ok || !r.data) throw new Error(r.error);
      setUser(r.data.user);
    },
    [],
  );

  const value = useMemo(
    () => ({ status, user, signupEnabled, login, signup, logout, changePassword }),
    [status, user, signupEnabled, login, signup, logout, changePassword],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}
