"use client";

import * as SelectPrimitive from "@radix-ui/react-select";
import { Check, ChevronDown } from "lucide-react";
import { useId } from "react";
import { cn } from "@/lib/cn";

/**
 * Select — a closed list the user picks from (timezone, calendar, precedence
 * category). Radix gives typeahead, arrow keys, `aria-activedescendant` and the
 * portalled listbox; we give it the surface.
 *
 * `value` is a string because every use here is an id or an enum; the label is
 * looked up from `items` so the trigger never shows a raw slug.
 */

export type SelectOption = { value: string; label: string; disabled?: boolean };

export type SelectProps = {
  value: string;
  onValueChange: (value: string) => void;
  items: SelectOption[];
  label: string;
  /** Shown when nothing is selected yet. */
  placeholder?: string;
  disabled?: boolean;
  /** Portal target; defaults to `<body>`. The preview keeps it inside its panel. */
  container?: HTMLElement | null;
  className?: string;
};

export function Select({
  value,
  onValueChange,
  items,
  label,
  placeholder = "Select…",
  disabled,
  container,
  className,
}: SelectProps) {
  const id = useId();

  return (
    <div className={cn("flex flex-col gap-1", className)}>
      <label
        htmlFor={id}
        className="text-label-sm font-semibold uppercase tracking-[0.6px] text-muted"
      >
        {label}
      </label>
      <SelectPrimitive.Root
        value={value || undefined}
        onValueChange={onValueChange}
        disabled={disabled}
      >
        <SelectPrimitive.Trigger
          id={id}
          data-testid="select-trigger"
          className={cn(
            "flex h-9 w-full items-center justify-between gap-2 rounded-control border border-hairline",
            "bg-surface-2 px-3 text-body-md text-ink",
            "focus-visible:ring-2 focus-visible:ring-primary/40 focus-visible:outline-none",
            "disabled:pointer-events-none disabled:opacity-50",
            "data-[placeholder]:text-muted",
          )}
        >
          <SelectPrimitive.Value placeholder={placeholder} />
          <SelectPrimitive.Icon>
            <ChevronDown aria-hidden className="size-4 text-muted" />
          </SelectPrimitive.Icon>
        </SelectPrimitive.Trigger>

        <SelectPrimitive.Portal container={container ?? undefined}>
          <SelectPrimitive.Content
            data-testid="select-content"
            position="popper"
            sideOffset={6}
            className="z-50 min-w-[var(--radix-select-trigger-width)] rounded-card border border-hairline bg-surface-2 p-1 text-ink shadow-soft"
          >
            <SelectPrimitive.Viewport>
              {items.map((item) => (
                <SelectPrimitive.Item
                  key={item.value}
                  value={item.value}
                  disabled={item.disabled}
                  className={cn(
                    "flex cursor-default select-none items-center justify-between gap-2 rounded-sm px-2 py-1.5",
                    "text-body-md outline-none data-[highlighted]:bg-surface-3",
                    "data-[disabled]:pointer-events-none data-[disabled]:opacity-50",
                  )}
                >
                  <SelectPrimitive.ItemText>{item.label}</SelectPrimitive.ItemText>
                  <SelectPrimitive.ItemIndicator>
                    <Check aria-hidden className="size-3.5 text-primary" />
                  </SelectPrimitive.ItemIndicator>
                </SelectPrimitive.Item>
              ))}
            </SelectPrimitive.Viewport>
          </SelectPrimitive.Content>
        </SelectPrimitive.Portal>
      </SelectPrimitive.Root>
    </div>
  );
}
