"use client";

import { forwardRef } from "react";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { Loader2 } from "lucide-react";
import { cn } from "@/lib/cn";

/**
 * The one button in the app (plan 07 §2). Variants are the sheet's: primary for
 * the ordinary action, gold for capture/commit (the CTA the sheet marks), ghost
 * for tertiary, danger for the two destructive confirms.
 */

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger" | "gold";
export type ButtonSize = "sm" | "md";

const VARIANT: Record<ButtonVariant, string> = {
  primary: "bg-primary text-on-primary hover:opacity-90",
  secondary: "border border-hairline bg-surface-2 text-ink hover:bg-surface-3",
  ghost: "text-muted hover:bg-surface-2 hover:text-ink",
  danger: "bg-error text-on-error hover:opacity-90",
  gold: "bg-amber text-on-warning hover:opacity-90",
};

const SIZE: Record<ButtonSize, string> = {
  sm: "h-8 gap-1.5 px-3",
  md: "h-10 gap-2 px-4",
};

export type ButtonProps = Omit<ButtonHTMLAttributes<HTMLButtonElement>, "type"> & {
  variant?: ButtonVariant;
  size?: ButtonSize;
  /**
   * Disables the button and shows a spinner. The label stays in the DOM so the
   * button keeps its accessible name while it is busy.
   */
  loading?: boolean;
  /** Leading icon; ignored while `loading` (the spinner takes its place). */
  icon?: ReactNode;
  type?: "button" | "submit" | "reset";
};

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  {
    variant = "primary",
    size = "md",
    loading = false,
    icon,
    type = "button",
    className,
    children,
    disabled,
    ...rest
  },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      data-loading={loading || undefined}
      className={cn(
        "inline-flex select-none items-center justify-center rounded-control text-label-lg font-semibold whitespace-nowrap",
        "transition-[opacity,background-color,color] duration-[var(--dur-state)]",
        "focus-visible:ring-2 focus-visible:ring-primary/40 focus-visible:outline-none",
        "disabled:pointer-events-none disabled:opacity-50",
        VARIANT[variant],
        SIZE[size],
        className,
      )}
      {...rest}
    >
      {loading ? <Loader2 aria-hidden className="size-4 animate-spin" /> : icon}
      {children}
    </button>
  );
});
