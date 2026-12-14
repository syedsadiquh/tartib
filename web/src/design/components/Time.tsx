import { cn } from "@/lib/cn";

/**
 * A wall-clock time, rendered in the settings timezone (plan 07 §2).
 *
 * The timezone is a required prop on purpose: this component runs on the server
 * and in the browser, and an implicit "device timezone" is the difference
 * between 13:20 and 08:50 for anyone travelling. WEB-04's settings hook supplies
 * the real value; there is no default here to drift from the settings schema.
 */

export function formatTime(value: string | Date, timeZone: string): string {
  const date = typeof value === "string" ? new Date(value) : value;
  if (Number.isNaN(date.getTime())) return "--:--";

  return new Intl.DateTimeFormat("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
    timeZone,
  }).format(date);
}

export type TimeProps = {
  value: string | Date;
  timeZone: string;
  /** Appends a zone label, for places where the reader may be elsewhere. */
  withZone?: boolean;
  className?: string;
};

export function Time({ value, timeZone, withZone = false, className }: TimeProps) {
  return (
    <time
      dateTime={typeof value === "string" ? value : value.toISOString()}
      data-testid="time"
      className={cn("font-mono text-mono-md font-medium tabular-nums", className)}
    >
      {formatTime(value, timeZone)}
      {withZone ? <span className="ml-1 text-label-sm text-muted">{timeZone}</span> : null}
    </time>
  );
}
