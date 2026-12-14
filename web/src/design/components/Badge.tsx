import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

/**
 * Small status pill (plan 07 §2). Two shapes:
 *
 * - a tone label — priority (HIGH/MED/LOW) and proposal/agent states
 *   (NEW/MOVED/FLAG/HELD/AUTO/AI) from §0.1 and AGT-7;
 * - a count — `<Badge count={3} />`, mono and tabular so a changing number does
 *   not reflow the row it sits in.
 *
 * Every tone carries its own word, never colour alone.
 */

export type BadgeTone = "high" | "med" | "low" | "new" | "moved" | "flag" | "held" | "auto" | "ai";

/** tone → the token its text and tint come from. */
const TONE: Record<BadgeTone, { label: string; token: `--${string}` }> = {
  high: { label: "HIGH", token: "--error" },
  med: { label: "MED", token: "--amber" },
  low: { label: "LOW", token: "--slateblock" },
  new: { label: "NEW", token: "--violet" },
  moved: { label: "MOVED", token: "--primary" },
  flag: { label: "FLAG", token: "--flag" },
  held: { label: "HELD", token: "--amber" },
  auto: { label: "AUTO", token: "--auto" },
  ai: { label: "AI", token: "--ai" },
};

export type BadgeProps = {
  tone?: BadgeTone;
  /** Overrides the tone's default word (e.g. "3 changes waiting"). */
  children?: ReactNode;
  /** Renders a count instead of a label. */
  count?: number;
  className?: string;
};

export function Badge({ tone, children, count, className }: BadgeProps) {
  if (count !== undefined) {
    return (
      <span
        data-testid="badge-count"
        className={cn(
          "inline-flex min-w-5 items-center justify-center rounded-full bg-surface-3 px-1.5",
          "font-mono text-mono-sm font-medium tabular-nums text-ink",
          className,
        )}
      >
        {count}
      </span>
    );
  }

  const resolved = TONE[tone ?? "low"];
  return (
    <span
      data-testid="badge"
      data-tone={tone ?? "low"}
      className={cn(
        "inline-flex items-center rounded-full px-2 py-0.5",
        "text-label-sm font-semibold uppercase tracking-[0.6px]",
        className,
      )}
      style={{
        color: `var(${resolved.token})`,
        background: `color-mix(in srgb, var(${resolved.token}) 14%, transparent)`,
      }}
    >
      {children ?? resolved.label}
    </span>
  );
}
