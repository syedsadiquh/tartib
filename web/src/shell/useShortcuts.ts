"use client";

import { useEffect, useRef } from "react";
import {
  comboOf,
  isPrefix,
  isTypingTarget,
  matchShortcut,
  SEQUENCE_TIMEOUT_MS,
  type ShortcutId,
} from "./shortcuts";

export type ShortcutHandlers = Partial<Record<ShortcutId, () => void>>;

/**
 * Bind the global shortcuts (WEB-03).
 *
 * Handlers arrive as a plain object and are read through a ref, so a screen can
 * pass fresh closures on every render without rebinding the listener — the
 * classic bug here is a `keydown` listener that captured the first render's
 * callback and navigates with yesterday's state.
 *
 * Sequences are stateful: `g` alone is held as a pending prefix for
 * `SEQUENCE_TIMEOUT_MS`, and the next key either completes it (`g t`) or starts
 * over. Bare keys are ignored while a field has focus.
 */
export function useShortcuts(handlers: ShortcutHandlers, enabled = true): void {
  const pending = useRef<string[]>([]);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const latest = useRef(handlers);

  // Written in an effect, not during render: the listener reads the newest
  // handlers, and mutating a ref while rendering is a concurrent-rendering bug.
  useEffect(() => {
    latest.current = handlers;
  });

  useEffect(() => {
    if (!enabled) return;

    const reset = () => {
      pending.current = [];
      if (timer.current) {
        clearTimeout(timer.current);
        timer.current = null;
      }
    };

    const onKeyDown = (event: KeyboardEvent) => {
      const hasMod = event.metaKey || event.ctrlKey;
      if (!hasMod && isTypingTarget(event.target)) {
        reset();
        return;
      }

      const combo = [...pending.current, ...comboOf(event)];
      const id = matchShortcut(combo);

      if (id) {
        event.preventDefault();
        reset();
        latest.current[id]?.();
        return;
      }

      if (isPrefix(combo)) {
        event.preventDefault();
        pending.current = combo;
        if (timer.current) clearTimeout(timer.current);
        timer.current = setTimeout(reset, SEQUENCE_TIMEOUT_MS);
        return;
      }

      reset();
    };

    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      reset();
    };
  }, [enabled]);
}

/** The `goto:` shortcuts as paths, so the shell and the palette agree. */
export const GOTO_PATHS = {
  "goto:today": "/today",
  "goto:week": "/week",
  "goto:tasks": "/tasks",
  "goto:habits": "/habits",
  "goto:prayers": "/prayers",
} as const;

export type { ShortcutId };
