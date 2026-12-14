"use client";

import { useQuery, useQueryClient, type QueryKey } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api } from "../client";
import { qk } from "../keys";
import { unwrap } from "../result";

/**
 * Live refresh (WEB-28, D-29).
 *
 * The server owns `data_version`, bumped by every write that changes the plan.
 * Polling it is the cheap way to notice a change made somewhere else — the
 * worker applying a plan, another tab, the calendar sync — without a websocket
 * and without refetching five read models on a timer.
 *
 * Three rates, all from the plan:
 * - **5 s** while the tab is visible: the ordinary case.
 * - **1 s for 20 s after a mutation settles**: the user just changed something,
 *   so the derived views are about to change too and the lag is visible.
 * - **off** while hidden, and an immediate check on focus or reconnect — a
 *   background tab polling for hours is battery for nobody.
 */

export const LIVE_INTERVAL_MS = 5_000;
export const BURST_INTERVAL_MS = 1_000;
export const BURST_WINDOW_MS = 20_000;

/**
 * How long to wait before the next poll, or `false` for "do not poll".
 *
 * Pure, so the three rates are testable without timers or a DOM.
 */
export function pollInterval(visible: boolean, burstUntil: number, now: number): number | false {
  if (!visible) return false;
  return now < burstUntil ? BURST_INTERVAL_MS : LIVE_INTERVAL_MS;
}

/** Everything derived from the plan, which is what a `data_version` bump invalidates. */
export const LIVE_KEYS: QueryKey[] = [
  qk.today(),
  qk.weekAll(),
  qk.plan(),
  qk.tasksAll(),
  qk.habits(),
  qk.prayersAll(),
  qk.decisions(),
];

export function useLiveVersion() {
  const queryClient = useQueryClient();
  const burstUntil = useRef(0);
  const lastVersion = useRef<number | null>(null);
  const [visible, setVisible] = useState(
    // Read the document on the first render: initialising to `true` and
    // correcting in an effect fires one request from a background tab, which is
    // exactly the request this hook exists to avoid.
    () => typeof document === "undefined" || document.visibilityState !== "hidden",
  );

  useEffect(() => {
    const update = () => setVisible(document.visibilityState !== "hidden");
    update();
    document.addEventListener("visibilitychange", update);
    window.addEventListener("focus", update);
    window.addEventListener("online", update);
    return () => {
      document.removeEventListener("visibilitychange", update);
      window.removeEventListener("focus", update);
      window.removeEventListener("online", update);
    };
  }, []);

  const { data } = useQuery({
    queryKey: qk.version(),
    queryFn: async () => unwrap(await api.GET("/api/v1/version"), "GET /version"),
    enabled: visible,
    refetchInterval: () => pollInterval(visible, burstUntil.current, Date.now()),
    refetchOnWindowFocus: true,
    // A version probe is one row; it is never worth serving from cache.
    staleTime: 0,
  });

  // A settled mutation starts the fast window. Subscribing to the cache rather
  // than to each hook means a mutation added tomorrow gets this for free.
  useEffect(() => {
    return queryClient.getMutationCache().subscribe((event) => {
      if (event.type !== "updated") return;
      const action = (event as { action?: { type?: string } }).action;
      if (action?.type !== "success" && action?.type !== "error") return;
      burstUntil.current = Date.now() + BURST_WINDOW_MS;
      void queryClient.invalidateQueries({ queryKey: qk.version() });
    });
  }, [queryClient]);

  // A changed version invalidates the derived reads. The first answer only
  // records the baseline: the initial fetch is not a change.
  useEffect(() => {
    if (!data) return;
    const version = data.data_version;
    if (lastVersion.current === null) {
      lastVersion.current = version;
      return;
    }
    if (lastVersion.current === version) return;
    lastVersion.current = version;
    for (const key of LIVE_KEYS) void queryClient.invalidateQueries({ queryKey: key });
  }, [data, queryClient]);

  return data;
}

/**
 * The ⇄ badge's pulse (WEB-03 §3.2): true for a moment when `ask_count` goes from
 * zero to something, which is the one transition the user must not miss.
 */
export function usePulseOnIncrease(value: number, durationMs = 1_200): boolean {
  const previous = useRef(value);
  const [pulsing, setPulsing] = useState(false);

  useEffect(() => {
    const rose = previous.current === 0 && value > 0;
    previous.current = value;
    if (!rose) return;
    setPulsing(true);
    const timer = setTimeout(() => setPulsing(false), durationMs);
    return () => clearTimeout(timer);
  }, [value, durationMs]);

  return pulsing;
}
