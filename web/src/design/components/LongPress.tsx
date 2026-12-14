"use client";

import { useCallback, useEffect, useRef, type ReactNode } from "react";

/**
 * LongPress — the mobile gesture that reveals an item's alternative action
 * (plan 07 §2): hold 450 ms, feel a 10 ms buzz, and the same menu a desktop
 * right-click gives you.
 *
 * Three details make it usable rather than infuriating:
 * - moving more than 8 px cancels it, so a scroll that starts on a row does not
 *   fire an action halfway down the page;
 * - a pointer that leaves the element cancels it;
 * - the desktop `contextmenu` event is suppressed and routed to the same
 *   callback, so one handler serves both platforms instead of two behaviours
 *   that drift apart.
 *
 * Timings are props with defaults: they are UI feel, not scheduling, so they do
 * not belong in the settings seed (SET-0 is about schedule numbers).
 */

export type LongPressProps = {
  onLongPress: () => void;
  children: ReactNode;
  /** Hold time before the action fires. */
  delayMs?: number;
  /** Movement, in px, that means "this was a scroll, not a hold". */
  moveTolerance?: number;
  disabled?: boolean;
  className?: string;
};

export function LongPress({
  onLongPress,
  children,
  delayMs = 450,
  moveTolerance = 8,
  disabled,
  className,
}: LongPressProps) {
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const origin = useRef<{ x: number; y: number } | null>(null);
  const fired = useRef(false);

  const clear = useCallback(() => {
    if (timer.current !== null) {
      clearTimeout(timer.current);
      timer.current = null;
    }
    origin.current = null;
  }, []);

  useEffect(() => clear, [clear]);

  function start(event: React.PointerEvent) {
    if (disabled) return;
    fired.current = false;
    origin.current = { x: event.clientX, y: event.clientY };
    timer.current = setTimeout(() => {
      timer.current = null;
      fired.current = true;
      if (typeof navigator !== "undefined" && typeof navigator.vibrate === "function") {
        navigator.vibrate(10);
      }
      onLongPress();
    }, delayMs);
  }

  function move(event: React.PointerEvent) {
    if (!origin.current) return;
    const dx = Math.abs(event.clientX - origin.current.x);
    const dy = Math.abs(event.clientY - origin.current.y);
    if (dx > moveTolerance || dy > moveTolerance) clear();
  }

  return (
    <div
      data-testid="long-press"
      className={className}
      onPointerDown={start}
      onPointerMove={move}
      onPointerUp={clear}
      onPointerCancel={clear}
      onPointerLeave={clear}
      onContextMenu={(event) => {
        if (disabled) return;
        // Desktop right-click is the same gesture, not a second menu.
        event.preventDefault();
        onLongPress();
      }}
    >
      {children}
    </div>
  );
}
