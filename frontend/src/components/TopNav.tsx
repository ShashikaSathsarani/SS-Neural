import { Bell, Search } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "@tanstack/react-router";

export function TopNav() {
  const [ago, setAgo] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setAgo((a) => (a + 1) % 60), 1000);
    return () => clearInterval(t);
  }, []);
  return (
    <header className="flex flex-wrap items-center gap-4 px-6 py-4">
      {/* Notification bell — moved to top-left corner */}
      <button
        className="relative grid h-10 w-10 shrink-0 place-items-center rounded-lg border bg-card hover:bg-card-hover transition"
        aria-label="Notifications"
      >
        <Bell className="h-4 w-4" />
        <span className="absolute right-2 top-2 h-2 w-2 rounded-full bg-gold" />
      </button>

      {/* Brand wordmark */}
      <Link to="/" className="flex flex-col leading-none">
        <span className="font-display text-lg font-bold tracking-tight">
          SS <span className="text-gold-light">Neural</span>
        </span>
        <span className="text-[10px] font-medium uppercase tracking-[0.18em] text-muted-foreground">
          AI Trading
        </span>
      </Link>
      <span className="rounded bg-gold/10 px-1.5 py-0.5 text-[10px] font-medium text-gold">
        v2.0
      </span>

      {/* Search */}
      <div className="relative min-w-0 flex-1 max-w-md">
        <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
        <input
          placeholder="Search symbol… BTC, ETH, SOL"
          className="w-full rounded-xl border bg-card py-2 pl-9 pr-3 text-sm text-white placeholder:text-muted-foreground focus:border-gold/50 focus:outline-none"
        />
      </div>

      {/* Right side — status */}
      <div className="flex items-center gap-4">
        <div className="flex items-center gap-2 text-xs text-muted-foreground">
          <span className="h-2 w-2 rounded-full bg-profit pulse-dot" />
          Backend Connected
        </div>
        <div className="hidden text-xs text-muted-foreground sm:block font-mono-data">
          Updated {ago}s ago
        </div>
      </div>
    </header>
  );
}
