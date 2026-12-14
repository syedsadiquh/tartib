"use client";

import { useId } from "react";
import { cn } from "@/lib/cn";

/**
 * DateInput — a calendar day, "YYYY-MM-DD" (plan 07 §2).
 *
 * This wraps the platform date input rather than drawing a picker. A custom
 * calendar would have to re-earn keyboard entry, screen-reader semantics and
 * the OS date picker that a phone already owns; for a single-user app picking
 * "the day I want to plan", the native control is better and cheaper.
 *
 * What we do add: our tokens, a real label, the bounds passed straight through,
 * and a value that is always the ISO day the API expects.
 */

export type DateInputProps = {
  /** "YYYY-MM-DD". */
  value: string;
  onValueChange: (value: string) => void;
  label: string;
  /** Inclusive earliest day, "YYYY-MM-DD". */
  min?: string;
  /** Inclusive latest day, "YYYY-MM-DD". */
  max?: string;
  disabled?: boolean;
  className?: string;
};

export function DateInput({
  value,
  onValueChange,
  label,
  min,
  max,
  disabled,
  className,
}: DateInputProps) {
  const id = useId();

  return (
    <div className={cn("flex flex-col gap-1", className)}>
      <label
        htmlFor={id}
        className="text-label-sm font-semibold uppercase tracking-[0.6px] text-muted"
      >
        {label}
      </label>
      <input
        id={id}
        type="date"
        value={value}
        min={min}
        max={max}
        disabled={disabled}
        data-testid="date-input"
        onChange={(event) => onValueChange(event.target.value)}
        className={cn(
          "h-9 rounded-control border border-hairline bg-surface-2 px-3 text-body-md text-ink",
          "tabular-nums focus-visible:ring-2 focus-visible:ring-primary/40 focus-visible:outline-none",
          "disabled:pointer-events-none disabled:opacity-50",
          // The native indicator is a dark glyph on our dark surface otherwise.
          "[color-scheme:inherit] [&::-webkit-calendar-picker-indicator]:opacity-60",
        )}
      />
    </div>
  );
}
