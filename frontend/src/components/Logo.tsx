import { Link } from "@tanstack/react-router";

/**
 * SS Neural brand logo (served from /public). Renders as a rounded
 * gold-ringed tile so it reads cleanly against dark surfaces and as small
 * as a sidebar icon.
 */
export function Logo({ size = 40, withRing = true, className = "" }: { size?: number; withRing?: boolean; className?: string }) {
  return (
    <span
      className={`relative inline-flex shrink-0 items-center justify-center overflow-hidden rounded-2xl ${className}`}
      style={{
        width: size,
        height: size,
        padding: withRing ? Math.max(2, size * 0.06) : 0,
        background: withRing
          ? "linear-gradient(135deg, rgba(201,169,110,0.18), rgba(232,201,154,0.06))"
          : "transparent",
        border: withRing ? "1px solid rgba(201,169,110,0.35)" : "none",
        boxShadow: withRing ? "0 4px 18px rgba(201,169,110,0.18)" : "none",
      }}
    >
      <img
        src="/ss-neural-logo.jpg"
        alt="SS Neural"
        width={size}
        height={size}
        decoding="async"
        className="h-full w-full rounded-xl object-cover"
        style={{ display: "block" }}
      />
    </span>
  );
}

/** Clickable brand lockup — logo + wordmark — used in the top nav. */
export function BrandMark({ to = "/" }: { to?: string }) {
  return (
    <Link to={to} className="group flex items-center gap-2.5">
      <Logo size={36} />
      <span className="flex flex-col leading-none">
        <span className="font-display text-lg font-bold tracking-tight">
          SS <span className="text-gold-light">Neural</span>
        </span>
        <span className="text-[10px] font-medium uppercase tracking-[0.18em] text-muted-foreground">
          AI Trading
        </span>
      </span>
    </Link>
  );
}
