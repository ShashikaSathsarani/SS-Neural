import { useState, type FormEvent, type ReactNode } from "react";
import { Loader2, Lock } from "lucide-react";
import { Logo } from "@/components/Logo";
import { useAuth } from "@/lib/auth";

/**
 * Shown instead of the dashboard until the user signs in.
 * "Create account" appears only when the backend has an invite code set
 * (SIGNUP_CODE in backend/.env); otherwise accounts are created by the
 * owner with scripts/manage_users.py.
 */

const MIN_PASSWORD = 10;

function Field({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <label className="block">
      <span className="mb-1 block text-xs text-muted-foreground">{label}</span>
      {children}
    </label>
  );
}

const inputClass =
  "w-full rounded-xl border bg-background/60 px-3 py-2.5 text-sm text-white placeholder:text-muted-foreground focus:border-gold/60 focus:outline-none";

export function LoginPage() {
  const { login, signup, signupEnabled } = useAuth();
  const [mode, setMode] = useState<"signin" | "signup">("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [name, setName] = useState("");
  const [invite, setInvite] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const isSignup = mode === "signup" && signupEnabled;

  function switchMode(next: "signin" | "signup") {
    setMode(next);
    setError("");
    setPassword("");
    setConfirm("");
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");
    if (!email.trim() || !password) {
      setError("Enter your email and password.");
      return;
    }
    if (isSignup) {
      if (!name.trim()) return setError("Enter your name.");
      if (password.length < MIN_PASSWORD)
        return setError(`Password must be at least ${MIN_PASSWORD} characters.`);
      if (password !== confirm) return setError("Passwords don't match.");
      if (!invite.trim()) return setError("Enter the invite code.");
    }
    setBusy(true);
    try {
      if (isSignup) {
        await signup({
          email,
          password,
          displayName: name,
          inviteCode: invite,
        });
      } else {
        await login(email, password);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4">
      <div className="w-full max-w-sm">
        <div className="mb-6 flex flex-col items-center gap-3 text-center">
          <Logo size={56} />
          <div>
            <div className="font-display text-2xl font-bold tracking-tight">
              SS <span className="text-gold-light">Neural</span>
            </div>
            <div className="text-[10px] font-medium uppercase tracking-[0.18em] text-muted-foreground">
              AI Trading
            </div>
          </div>
        </div>

        <section className="card-surface card-in">
          <div className="mb-5 flex items-center gap-2">
            <Lock className="h-4 w-4 text-gold" />
            <h1 className="font-display text-base font-bold">
              {isSignup ? "Create your account" : "Sign in"}
            </h1>
          </div>

          <form onSubmit={onSubmit} className="space-y-3" noValidate>
            {isSignup && (
              <Field label="Name">
                <input
                  className={inputClass}
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  autoComplete="name"
                  placeholder="Your name"
                />
              </Field>
            )}
            <Field label="Email">
              <input
                className={inputClass}
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                autoComplete="email"
                placeholder="you@example.com"
                autoFocus
              />
            </Field>
            <Field label="Password">
              <input
                className={inputClass}
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete={isSignup ? "new-password" : "current-password"}
                placeholder={isSignup ? `At least ${MIN_PASSWORD} characters` : ""}
              />
            </Field>
            {isSignup && (
              <>
                <Field label="Repeat password">
                  <input
                    className={inputClass}
                    type="password"
                    value={confirm}
                    onChange={(e) => setConfirm(e.target.value)}
                    autoComplete="new-password"
                  />
                </Field>
                <Field label="Invite code">
                  <input
                    className={inputClass}
                    value={invite}
                    onChange={(e) => setInvite(e.target.value)}
                    autoComplete="off"
                    placeholder="From the app owner"
                  />
                </Field>
              </>
            )}

            {error && (
              <p role="alert" className="rounded-lg bg-loss/10 px-3 py-2 text-xs text-loss">
                {error}
              </p>
            )}

            <button
              type="submit"
              disabled={busy}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-gold py-2.5 text-sm font-semibold text-primary-foreground transition hover:opacity-90 disabled:opacity-60"
            >
              {busy && <Loader2 className="h-4 w-4 animate-spin" />}
              {isSignup ? "Create account" : "Sign in"}
            </button>
          </form>

          {signupEnabled && (
            <p className="mt-4 text-center text-xs text-muted-foreground">
              {isSignup ? "Already have an account? " : "Have an invite code? "}
              <button
                type="button"
                onClick={() => switchMode(isSignup ? "signin" : "signup")}
                className="text-gold-light hover:underline"
              >
                {isSignup ? "Sign in" : "Create an account"}
              </button>
            </p>
          )}
        </section>

        <p className="mt-4 text-center text-[10px] text-muted-foreground">
          Paper trading and research only. No real orders are placed.
        </p>
      </div>
    </div>
  );
}

/** Shows the dashboard only when signed in. */
export function AuthGate({ children }: { children: ReactNode }) {
  const { status } = useAuth();
  if (status === "loading") {
    return (
      <div className="flex min-h-screen items-center justify-center bg-background">
        <Loader2 className="h-6 w-6 animate-spin text-gold" aria-label="Loading" />
      </div>
    );
  }
  if (status === "signedOut") return <LoginPage />;
  return <>{children}</>;
}
