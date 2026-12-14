"use client";

import * as SwitchPrimitive from "@radix-ui/react-switch";
import { useId } from "react";
import { cn } from "@/lib/cn";

/**
 * Switch — a setting that takes effect immediately (plan 07 §2). Radix supplies
 * `role="switch"`, `aria-checked` and the Space/Enter handling; the label is
 * wired to the control with `useId` so a click on the words toggles it too.
 */

export type SwitchProps = {
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
  label: string;
  /** One line under the label explaining what the switch actually changes. */
  description?: string;
  disabled?: boolean;
  className?: string;
};

export function Switch({
  checked,
  onCheckedChange,
  label,
  description,
  disabled,
  className,
}: SwitchProps) {
  const id = useId();

  return (
    <div className={cn("flex items-start justify-between gap-3", className)}>
      <div className="min-w-0">
        <label htmlFor={id} className="text-title-sm text-ink">
          {label}
        </label>
        {description ? <p className="mt-0.5 text-body-sm text-muted">{description}</p> : null}
      </div>
      <SwitchPrimitive.Root
        id={id}
        checked={checked}
        onCheckedChange={onCheckedChange}
        disabled={disabled}
        data-testid="switch"
        className={cn(
          "relative h-6 w-10 shrink-0 rounded-full border border-hairline transition-colors",
          "duration-[var(--dur-state)] focus-visible:ring-2 focus-visible:ring-primary/40 focus-visible:outline-none",
          "data-[state=checked]:bg-primary data-[state=unchecked]:bg-surface-3",
          "disabled:pointer-events-none disabled:opacity-50",
        )}
      >
        <SwitchPrimitive.Thumb
          className={cn(
            "block size-4 rounded-full bg-ink transition-transform duration-[var(--dur-state)]",
            "data-[state=checked]:translate-x-5 data-[state=checked]:bg-on-primary data-[state=unchecked]:translate-x-1",
          )}
        />
      </SwitchPrimitive.Root>
    </div>
  );
}
