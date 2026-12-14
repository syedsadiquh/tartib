"use client";

import { ChevronDown, ChevronUp } from "lucide-react";
import { useId, useState } from "react";
import { cn } from "@/lib/cn";

/**
 * TimeInput — a wall-clock time, always 24-hour "HH:MM" (plan 07 §2). No AM/PM,
 * no locale formatting: the value that leaves this component is the string the
 * API and the engine speak, so a 9:05 PM bedtime is "21:05" everywhere.
 *
 * `stepMinutes` is required and comes from settings (slot granularity). It is
 * deliberately not defaulted here — SET-0 says the number lives in the seed, and
 * a default in a component is exactly the hard-coded scheduling constant that
 * rule forbids.
 *
 * Typing is a draft: it is only committed when it parses to a real time, and an
 * unparseable draft reverts on blur rather than silently becoming midnight.
 */

export type TimeInputProps = {
  /** "HH:MM" in 24-hour form. */
  value: string;
  onValueChange: (value: string) => void;
  label: string;
  /** Granularity of a nudge, in minutes, from settings. */
  stepMinutes: number;
  disabled?: boolean;
  className?: string;
};

const DAY = 24 * 60;

function parse(value: string): number | null {
  const match = /^(\d{1,2}):(\d{2})$/.exec(value.trim());
  if (!match) return null;
  const hours = Number(match[1]);
  const minutes = Number(match[2]);
  if (hours > 23 || minutes > 59) return null;
  return hours * 60 + minutes;
}

function format(total: number): string {
  const wrapped = ((total % DAY) + DAY) % DAY;
  const hours = Math.floor(wrapped / 60);
  const minutes = wrapped % 60;
  return `${String(hours).padStart(2, "0")}:${String(minutes).padStart(2, "0")}`;
}

export function TimeInput({
  value,
  onValueChange,
  label,
  stepMinutes,
  disabled,
  className,
}: TimeInputProps) {
  const id = useId();
  const [draft, setDraft] = useState<string | null>(null);

  const shown = draft ?? value;

  function step(direction: 1 | -1) {
    const current = parse(draft ?? value);
    if (current === null) return;
    const next = format(current + direction * stepMinutes);
    setDraft(null);
    onValueChange(next);
  }

  function commitDraft() {
    if (draft === null) return;
    const parsed = parse(draft);
    if (parsed === null) {
      setDraft(null); // revert to the last good value
      return;
    }
    const next = format(parsed);
    setDraft(null);
    if (next !== value) onValueChange(next);
  }

  return (
    <div className={cn("flex flex-col gap-1", className)}>
      <label
        htmlFor={id}
        className="text-label-sm font-semibold uppercase tracking-[0.6px] text-muted"
      >
        {label}
      </label>

      <div className="flex h-9 items-center rounded-control border border-hairline bg-surface-2 pr-1">
        <input
          id={id}
          type="text"
          inputMode="numeric"
          autoComplete="off"
          placeholder="HH:MM"
          value={shown}
          disabled={disabled}
          data-testid="time-input"
          onChange={(event) => setDraft(event.target.value)}
          onBlur={commitDraft}
          onKeyDown={(event) => {
            if (event.key === "ArrowUp") {
              event.preventDefault();
              step(1);
            }
            if (event.key === "ArrowDown") {
              event.preventDefault();
              step(-1);
            }
            if (event.key === "Enter") {
              event.preventDefault();
              commitDraft();
            }
          }}
          className="min-w-0 flex-1 bg-transparent px-3 text-body-md text-ink tabular-nums placeholder:text-muted focus:outline-none"
        />

        <div className="flex flex-col">
          <button
            type="button"
            aria-label={`Increase ${label}`}
            disabled={disabled}
            onClick={() => step(1)}
            className="grid size-4 place-items-center rounded-sm text-muted hover:text-ink disabled:pointer-events-none disabled:opacity-40"
          >
            <ChevronUp aria-hidden className="size-3" />
          </button>
          <button
            type="button"
            aria-label={`Decrease ${label}`}
            disabled={disabled}
            onClick={() => step(-1)}
            className="grid size-4 place-items-center rounded-sm text-muted hover:text-ink disabled:pointer-events-none disabled:opacity-40"
          >
            <ChevronDown aria-hidden className="size-3" />
          </button>
        </div>
      </div>
    </div>
  );
}
