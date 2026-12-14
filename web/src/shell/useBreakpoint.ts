"use client";

import { useSyncExternalStore } from "react";

/**
 * Shell breakpoints (WEB-03, plan 07 §3.2–3.3).
 *
 * Two thresholds, both measured against the viewport rather than a device: at
 * 768 px the rail is replaced by the tab bar, and below 1100 px the rail keeps
 * its icons but loses its labels. Everything is a `matchMedia` subscription, so
 * a window resize re-renders without a resize listener of our own.
 */

/** `< 768px` is the mobile shell. */
export const DESKTOP_QUERY = "(min-width: 768px)";
/** `<= 1099px` keeps the rail but drops its labels. */
export const RAIL_COLLAPSED_QUERY = "(max-width: 1099px)";

export type ShellMode = "mobile" | "desktop";

/**
 * `matchMedia` listeners, cached per query.
 *
 * `useSyncExternalStore` compares `subscribe` by identity and resubscribes when
 * it changes, so a fresh arrow per render would detach and reattach the listener
 * on every keystroke elsewhere in the app.
 */
const subscriptions = new Map<string, (onChange: () => void) => () => void>();

function subscribe(query: string, onChange: () => void): () => void {
  let attach = subscriptions.get(query);
  if (!attach) {
    attach = (listener: () => void) => {
      const list = window.matchMedia(query);
      list.addEventListener("change", listener);
      return () => list.removeEventListener("change", listener);
    };
    subscriptions.set(query, attach);
  }
  return attach(onChange);
}

function read(query: string): boolean {
  return window.matchMedia(query).matches;
}

/**
 * Whether `query` currently matches.
 *
 * The server snapshot is `false` — the narrow layout — because the app is built
 * mobile-first and a phone is the case where a wrong first paint is most
 * visible. React uses that snapshot for the server render and the hydration
 * pass, then swaps in the real value on the first client render.
 */
export function useMediaQuery(query: string): boolean {
  return useSyncExternalStore(
    (onChange) => subscribe(query, onChange),
    () => read(query),
    () => false,
  );
}

/** Which shell to render: the tab bar and large title, or the rail and header. */
export function useBreakpoint(): ShellMode {
  return useMediaQuery(DESKTOP_QUERY) ? "desktop" : "mobile";
}

/** True when the rail is showing icons only. */
export function useRailCollapsed(): boolean {
  return useMediaQuery(RAIL_COLLAPSED_QUERY);
}
