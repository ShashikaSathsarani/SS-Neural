import { Link, useRouterState } from "@tanstack/react-router";
import {
  LayoutDashboard,
  Brain,
  Briefcase,
  Settings,
  BarChart3,
  ArrowLeftRight,
} from "lucide-react";
import { Logo } from "@/components/Logo";

const items = [
  { to: "/", icon: LayoutDashboard, label: "Home" },
  { to: "/signals", icon: Brain, label: "ML Insights" },
  { to: "/analytics", icon: BarChart3, label: "Analytics" },
  { to: "/converter", icon: ArrowLeftRight, label: "Converter" },
  { to: "/portfolio", icon: Briefcase, label: "Portfolio" },
  { to: "/settings", icon: Settings, label: "Settings" },
] as const;

export function Sidebar() {
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  return (
    <aside
      className="sticky top-0 flex h-screen w-16 shrink-0 flex-col items-center justify-between border-r py-5"
      style={{ backgroundColor: "var(--color-sidebar)" }}
    >
      <div className="flex flex-col items-center gap-6">
        <Link
          to="/"
          aria-label="SS Neural home"
          className="transition-transform hover:scale-105"
        >
          <Logo size={48} />
        </Link>
        <nav className="flex flex-col items-center gap-2">
          {items.map(({ to, icon: Icon, label }) => {
            const active = pathname === to;
            return (
              <Link
                key={to}
                to={to}
                aria-label={label}
                title={label}
                className={`group relative grid h-10 w-10 place-items-center rounded-lg transition-colors ${
                  active ? "bg-gold/10" : "hover:bg-white/5"
                }`}
              >
                {active && (
                  <span className="absolute left-0 top-1/2 h-6 w-0.5 -translate-y-1/2 rounded-r bg-gold" />
                )}
                <Icon
                  className={`h-5 w-5 ${active ? "text-gold" : "text-muted-foreground group-hover:text-white"}`}
                />
              </Link>
            );
          })}
        </nav>
      </div>
      <div className="grid h-9 w-9 place-items-center rounded-full bg-gradient-to-br from-gold to-gold-light text-xs font-semibold text-background">
        SS
      </div>
    </aside>
  );
}
