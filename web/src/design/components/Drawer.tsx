"use client";

import { X } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";
import { IconButton } from "./IconButton";

/**
 * Drawer — the right-hand panel *inside* the layout, not over it (plan 07 §2):
 * the task detail view opens here on `/tasks/:id` so the list stays visible and
 * the back button keeps working. It is deliberately not a dialog: no overlay, no
 * focus trap, no scroll lock. `Sheet` is the modal cousin.
 */

export type DrawerProps = {
  open: boolean;
  onClose: () => void;
  title: string;
  children?: ReactNode;
  footer?: ReactNode;
  className?: string;
};

export function Drawer({ open, onClose, title, children, footer, className }: DrawerProps) {
  if (!open) return null;

  return (
    <aside
      data-testid="drawer"
      aria-label={title}
      className={cn(
        "flex w-full flex-col rounded-panel border border-hairline bg-surface-1 text-ink shadow-card",
        "md:w-[420px] md:shrink-0",
        className,
      )}
    >
      <header className="flex items-center justify-between gap-3 border-b border-hairline px-4 py-3">
        <h2 className="text-headline-md text-ink">{title}</h2>
        <IconButton aria-label={`Close ${title}`} size="sm" onClick={onClose}>
          <X aria-hidden />
        </IconButton>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-3">{children}</div>

      {footer ? (
        <footer className="flex items-center justify-end gap-2 border-t border-hairline px-4 py-3">
          {footer}
        </footer>
      ) : null}
    </aside>
  );
}
