"use client";

import * as Dialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { PointerEvent as ReactPointerEvent, ReactNode } from "react";
import { cn } from "@/lib/cn";
import { IconButton } from "./IconButton";
import { SurfacePanel } from "./Surface";

/**
 * Sheet — Radix Dialog, `side="right"` on desktop and `"bottom"` on mobile
 * (plan 07 §2). Radix gives us the parts that are expensive to get right: focus
 * trap, Esc to close, focus returned to the trigger, `aria-modal`, and the
 * scroll lock. What is ours is the shape, the drag handle and the fact that a
 * bottom sheet can be dismissed by dragging it down.
 */

export type SheetSide = "right" | "bottom" | "center";

/** Drag further than this and the sheet closes; less and it springs back. */
export const DRAG_CLOSE_PX = 96;

export type SheetProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  side?: SheetSide;
  /** Required: an untitled dialog is a dialog a screen reader cannot announce. */
  title: string;
  description?: string;
  children?: ReactNode;
  footer?: ReactNode;
  /**
   * Render the portal inside this element instead of `document.body`. The design
   * preview uses it so a sheet opened from a light panel is light, not dark.
   */
  container?: HTMLElement | null;
  className?: string;
  /** Extra classes for the scrim — e.g. `md:hidden` when the same surface is a layout column on desktop. */
  overlayClassName?: string;
};

export function Sheet({
  open,
  onOpenChange,
  side = "right",
  title,
  description,
  children,
  footer,
  container,
  className,
  overlayClassName,
}: SheetProps) {
  const [dragOffset, setDragOffset] = useState(0);
  const dragStart = useRef<number | null>(null);
  const restoreFocusTo = useRef<HTMLElement | null>(null);

  /*
   * Focus returns to whatever opened the sheet. Radix does this itself when the
   * sheet is opened through `Dialog.Trigger`; ours is opened by a click handler
   * on a button elsewhere in the tree (a rail item, a palette row, a URL), so we
   * remember the opener ourselves rather than depend on a trigger element that
   * may not exist. A sheet that drops focus on <body> makes a keyboard user tab
   * from the top of the page again.
   */
  useEffect(() => {
    if (open) {
      restoreFocusTo.current = document.activeElement as HTMLElement | null;
      return;
    }
    const target = restoreFocusTo.current;
    restoreFocusTo.current = null;
    if (target && document.contains(target)) target.focus();
  }, [open]);

  function onPointerDown(event: ReactPointerEvent<HTMLDivElement>) {
    if (side !== "bottom") return;
    dragStart.current = event.clientY;
    event.currentTarget.setPointerCapture?.(event.pointerId);
  }

  function onPointerMove(event: ReactPointerEvent<HTMLDivElement>) {
    if (dragStart.current === null) return;
    // Downwards only: dragging up should not lift the sheet off its edge.
    setDragOffset(Math.max(0, event.clientY - dragStart.current));
  }

  function onPointerUp() {
    if (dragStart.current === null) return;
    const shouldClose = dragOffset > DRAG_CLOSE_PX;
    dragStart.current = null;
    setDragOffset(0);
    if (shouldClose) onOpenChange(false);
  }

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal container={container ?? undefined}>
        <Dialog.Overlay
          data-testid="sheet-overlay"
          className={cn("fixed inset-0 z-40 bg-[rgb(0_0_0/0.5)]", overlayClassName)}
        />
        <Dialog.Content
          data-testid="sheet"
          data-side={side}
          className={cn(
            "fixed z-50 flex flex-col text-ink",
            "focus:outline-none",
            side === "right"
              ? "inset-y-0 right-0 w-[min(420px,100vw)]"
              : side === "center"
                ? "top-1/2 left-1/2 max-h-[90dvh] w-[min(560px,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2"
                : "inset-x-0 bottom-0 max-h-[85vh]",
            className,
          )}
          style={
            side === "bottom" && dragOffset
              ? { transform: `translateY(${dragOffset}px)` }
              : undefined
          }
        >
          <SurfacePanel
            radius={side === "bottom" ? { topLeft: 22, topRight: 22 } : 22}
            shadow="soft"
            outerClassName="flex min-h-0 flex-1 flex-col"
            className="min-h-0 flex-1"
          >
            {side === "bottom" ? (
              <div
                data-testid="sheet-drag-handle"
                onPointerDown={onPointerDown}
                onPointerMove={onPointerMove}
                onPointerUp={onPointerUp}
                onPointerCancel={onPointerUp}
                className="flex touch-none justify-center py-2"
              >
                <span aria-hidden className="h-1 w-10 rounded-full bg-[var(--line-strong)]" />
              </div>
            ) : null}

            <header className="flex items-start justify-between gap-3 px-4 pt-4">
              <div>
                <Dialog.Title className="text-headline-md text-ink">{title}</Dialog.Title>
                {description ? (
                  <Dialog.Description className="mt-1 text-body-sm text-muted">
                    {description}
                  </Dialog.Description>
                ) : null}
              </div>
              <Dialog.Close asChild>
                <IconButton aria-label={`Close ${title}`} size="sm" variant="ghost">
                  <X aria-hidden />
                </IconButton>
              </Dialog.Close>
            </header>

            <div className="min-h-0 flex-1 overflow-y-auto px-4 py-3">{children}</div>

            {footer ? (
              <footer className="flex items-center justify-end gap-2 border-t border-hairline px-4 py-3">
                {footer}
              </footer>
            ) : null}
          </SurfacePanel>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
