"use client";

import { Minus, Plus } from "lucide-react";
import { useId } from "react";
import { cn } from "@/lib/cn";

/**
 * NumberStepper — a bounded integer the user nudges (how many subtasks, how many
 * days ahead, how many minutes of buffer). Typing is allowed as well as tapping,
 * because "12" is faster to type than twelve taps.
 *
 * Every change is clamped to `[min, max]`. Taps land on the step grid; typing
 * does not snap, because snapping on each keystroke makes "12" impossible to
 * type when the step is 5 — the first "1" would be rounded to 0 under the
 * user's cursor. Typing clamps, tapping steps.
 */

export type NumberStepperProps = {
  value: number;
  onChange: (value: number) => void;
  label: string;
  min: number;
  max: number;
  step?: number;
  /** Rendered after the number, e.g. "min" or "days". */
  unit?: string;
  disabled?: boolean;
  className?: string;
};

export function NumberStepper({
  value,
  onChange,
  label,
  min,
  max,
  step = 1,
  unit,
  disabled,
  className,
}: NumberStepperProps) {
  const id = useId();

  function commit(next: number, snap: boolean) {
    if (!Number.isFinite(next)) return;
    const stepped = snap ? min + Math.round((next - min) / step) * step : next;
    onChange(Math.min(max, Math.max(min, stepped)));
  }

  const atMin = value <= min;
  const atMax = value >= max;

  return (
    <div className={cn("flex flex-col gap-1", className)}>
      <label
        htmlFor={id}
        className="text-label-sm font-semibold uppercase tracking-[0.6px] text-muted"
      >
        {label}
      </label>

      <div className="flex h-9 items-center gap-1 rounded-control border border-hairline bg-surface-2 px-1">
        <button
          type="button"
          aria-label={`Decrease ${label}`}
          disabled={disabled || atMin}
          onClick={() => commit(value - step, true)}
          className="grid size-7 place-items-center rounded-sm text-muted hover:bg-surface-3 hover:text-ink disabled:pointer-events-none disabled:opacity-40"
        >
          <Minus aria-hidden className="size-3.5" />
        </button>

        <input
          id={id}
          type="number"
          inputMode="numeric"
          min={min}
          max={max}
          step={step}
          value={value}
          disabled={disabled}
          data-testid="number-input"
          onChange={(event) => commit(Number(event.target.value), false)}
          className="w-12 min-w-0 flex-1 bg-transparent text-center text-body-md text-ink tabular-nums focus:outline-none [appearance:textfield] [&::-webkit-inner-spin-button]:appearance-none"
        />

        {unit ? <span className="pr-1 text-body-sm text-muted">{unit}</span> : null}

        <button
          type="button"
          aria-label={`Increase ${label}`}
          disabled={disabled || atMax}
          onClick={() => commit(value + step, true)}
          className="grid size-7 place-items-center rounded-sm text-muted hover:bg-surface-3 hover:text-ink disabled:pointer-events-none disabled:opacity-40"
        >
          <Plus aria-hidden className="size-3.5" />
        </button>
      </div>
    </div>
  );
}
