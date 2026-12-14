"use client";

import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

/**
 * Chip — a parsed piece of a capture line ("tomorrow", "prayer", "45m"), tinted
 * by the field it came from. Clicking one opens its editor (plan 07 §2), so the
 * interactive form is a button that advertises a dialog rather than a plain
 * span: a keyboard user has to be able to reach the same editor.
 *
 * The tints come from the block tokens, never from a new hex, so a chip sits in
 * the same colour family as the block it will become.
 */

export type ChipVariant = "neutral" | "task" | "habit" | "prayer" | "meeting" | "flag";

const VARIANT_CLASSES: Record<ChipVariant, string> = {
  neutral: "bg-surface-3 text-muted",
  task: "bg-task-bg text-task",
  habit: "bg-habit-bg text-habit",
  prayer: "bg-prayer-bg text-prayer",
  meeting: "bg-meeting-bg text-meeting",
  flag: "bg-flag-bg text-flag",
};

export type ChipProps = {
  children: ReactNode;
  variant?: ChipVariant;
  /** Opens the field editor; makes the chip a button. */
  onClick?: () => void;
  /** Accessible name for the editor trigger when the text alone is ambiguous. */
  editLabel?: string;
  className?: string;
};

export function Chip({ children, variant = "neutral", onClick, editLabel, className }: ChipProps) {
  const classes = cn(
    "inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-body-sm",
    "border border-transparent",
    VARIANT_CLASSES[variant],
    onClick &&
      "hover:border-hairline focus-visible:ring-2 focus-visible:ring-primary/40 focus-visible:outline-none",
    className,
  );

  if (!onClick) {
    return (
      <span data-testid="chip" data-variant={variant} className={classes}>
        {children}
      </span>
    );
  }

  return (
    <button
      type="button"
      data-testid="chip"
      data-variant={variant}
      aria-label={editLabel}
      aria-haspopup="dialog"
      onClick={onClick}
      className={classes}
    >
      {children}
    </button>
  );
}
