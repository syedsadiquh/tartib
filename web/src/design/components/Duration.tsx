import { cn } from "@/lib/cn";

/**
 * Durations, always mono and tabular (plan 07 §1: "every time, duration,
 * countdown and count"). `1h 45m` by default, `1h45` when compact — the compact
 * form is for the narrow effort chip on a timeline block, where the space
 * between the units costs a character that does not fit.
 */

export function formatDuration(minutes: number, options?: { compact?: boolean }): string {
  // A negative duration is a caller bug, not a value to render: clamp so a bad
  // number shows "0m" instead of "-5m" in a block title.
  const total = Number.isFinite(minutes) ? Math.max(0, Math.round(minutes)) : 0;
  const hours = Math.floor(total / 60);
  const mins = total % 60;
  const compact = options?.compact ?? false;

  if (hours && mins) return compact ? `${hours}h${mins}` : `${hours}h ${mins}m`;
  if (hours) return `${hours}h`;
  return `${mins}m`;
}

export type DurationProps = {
  minutes: number;
  compact?: boolean;
  className?: string;
};

export function Duration({ minutes, compact = false, className }: DurationProps) {
  const label = formatDuration(minutes, { compact });
  return (
    <span
      data-testid="duration"
      className={cn("font-mono text-mono-md font-medium tabular-nums", className)}
    >
      {label}
    </span>
  );
}
