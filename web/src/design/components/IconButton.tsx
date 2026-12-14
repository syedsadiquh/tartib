"use client";

import { forwardRef } from "react";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { cn } from "@/lib/cn";

/**
 * An icon-only button. `aria-label` is required by the type, not by convention:
 * an icon button with no name is unreadable to a screen reader, and making it
 * optional is how that ships.
 */

export type IconButtonVariant = "ghost" | "secondary" | "primary";
export type IconButtonSize = "sm" | "md";

const VARIANT: Record<IconButtonVariant, string> = {
  ghost: "text-muted hover:bg-surface-2 hover:text-ink",
  secondary: "border border-hairline bg-surface-2 text-ink hover:bg-surface-3",
  primary: "bg-primary text-on-primary hover:opacity-90",
};

const SIZE: Record<IconButtonSize, string> = {
  sm: "size-8",
  md: "size-10",
};

export type IconButtonProps = Omit<
  ButtonHTMLAttributes<HTMLButtonElement>,
  "aria-label" | "type"
> & {
  "aria-label": string;
  variant?: IconButtonVariant;
  size?: IconButtonSize;
  type?: "button" | "submit" | "reset";
};

export const IconButton = forwardRef<HTMLButtonElement, IconButtonProps>(function IconButton(
  { variant = "ghost", size = "md", type = "button", className, children, ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      className={cn(
        "inline-flex shrink-0 items-center justify-center rounded-control",
        "transition-[background-color,color] duration-[var(--dur-state)]",
        "focus-visible:ring-2 focus-visible:ring-primary/40 focus-visible:outline-none",
        "disabled:pointer-events-none disabled:opacity-50",
        "[&_svg]:size-4",
        VARIANT[variant],
        SIZE[size],
        className,
      )}
      {...rest}
    >
      {children as ReactNode}
    </button>
  );
});
