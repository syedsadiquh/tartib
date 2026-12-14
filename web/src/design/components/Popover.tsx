"use client";

import * as PopoverPrimitive from "@radix-ui/react-popover";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

/**
 * Popover — Radix, with our surface (plan 07 §2). Used for the chip editors in
 * capture, the "why is this here" explainer and the per-block hover actions.
 *
 * The trigger is passed as an element and rendered `asChild`, so the caller's
 * own `Button`/`IconButton` keeps its styles and its accessible name; Radix adds
 * the aria wiring (`aria-expanded`, `aria-controls`) on top.
 */

export type PopoverProps = {
  trigger: ReactNode;
  children: ReactNode;
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  side?: "top" | "right" | "bottom" | "left";
  align?: "start" | "center" | "end";
  /** Portal target; defaults to `<body>`. The preview keeps it inside its panel. */
  container?: HTMLElement | null;
  className?: string;
};

export function Popover({
  trigger,
  children,
  open,
  onOpenChange,
  side = "bottom",
  align = "start",
  container,
  className,
}: PopoverProps) {
  return (
    <PopoverPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <PopoverPrimitive.Trigger asChild>{trigger}</PopoverPrimitive.Trigger>
      <PopoverPrimitive.Portal container={container ?? undefined}>
        <PopoverPrimitive.Content
          data-testid="popover"
          side={side}
          align={align}
          sideOffset={6}
          className={cn(
            "z-50 min-w-48 rounded-card border border-hairline bg-surface-2 p-3 text-ink shadow-soft",
            "focus:outline-none",
            className,
          )}
        >
          {children}
        </PopoverPrimitive.Content>
      </PopoverPrimitive.Portal>
    </PopoverPrimitive.Root>
  );
}
