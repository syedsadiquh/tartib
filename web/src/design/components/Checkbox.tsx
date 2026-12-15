"use client";

import * as CheckboxPrimitive from "@radix-ui/react-checkbox";
import { Check, Minus } from "lucide-react";
import { useId } from "react";
import { cn } from "@/lib/cn";

/**
 * Checkbox — for lists that are committed together (subtasks, import rows),
 * where a Switch would be the wrong promise: a switch says "this changes now".
 *
 * `indeterminate` is a real state, not a style: a parent checkbox with some
 * children ticked must report `mixed` to a screen reader.
 */

export type CheckboxProps = {
  checked: boolean | "indeterminate";
  onCheckedChange: (checked: boolean) => void;
  label: string;
  description?: string;
  /** The label stays for assistive tech but is not drawn — for rows whose
   *  own content already shows the text (a review card's title). */
  hideLabel?: boolean;
  disabled?: boolean;
  className?: string;
};

export function Checkbox({
  checked,
  onCheckedChange,
  label,
  description,
  hideLabel = false,
  disabled,
  className,
}: CheckboxProps) {
  const id = useId();
  const indeterminate = checked === "indeterminate";

  return (
    <div className={cn("flex items-start gap-2", className)}>
      <CheckboxPrimitive.Root
        id={id}
        checked={checked}
        onCheckedChange={(next) => onCheckedChange(next === true)}
        disabled={disabled}
        data-testid="checkbox"
        className={cn(
          "mt-0.5 flex size-4 shrink-0 items-center justify-center rounded-sm border border-hairline",
          "bg-surface-2 transition-colors duration-[var(--dur-state)]",
          "data-[state=checked]:border-primary data-[state=checked]:bg-primary data-[state=checked]:text-on-primary",
          "data-[state=indeterminate]:border-primary data-[state=indeterminate]:bg-primary data-[state=indeterminate]:text-on-primary",
          "focus-visible:ring-2 focus-visible:ring-primary/40 focus-visible:outline-none",
          "disabled:pointer-events-none disabled:opacity-50",
        )}
      >
        <CheckboxPrimitive.Indicator>
          {indeterminate ? (
            <Minus aria-hidden className="size-3" />
          ) : (
            <Check aria-hidden className="size-3" />
          )}
        </CheckboxPrimitive.Indicator>
      </CheckboxPrimitive.Root>
      <div className={cn("min-w-0", hideLabel && "sr-only")}>
        <label htmlFor={id} className="text-body-md text-ink">
          {label}
        </label>
        {description ? <p className="mt-0.5 text-body-sm text-muted">{description}</p> : null}
      </div>
    </div>
  );
}
