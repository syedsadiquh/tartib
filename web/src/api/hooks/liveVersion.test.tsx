import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { server } from "@/test/msw/server";
import { qk } from "../keys";
import {
  BURST_INTERVAL_MS,
  BURST_WINDOW_MS,
  LIVE_INTERVAL_MS,
  pollInterval,
  useLiveVersion,
  usePulseOnIncrease,
} from "./useLiveVersion";

/**
 * Live refresh (WEB-28). The plan's two tests — a version change invalidates the
 * derived reads, and a hidden tab polls nothing — plus the pure rate table, which
 * is where the three intervals are actually decided.
 */

const version = (dataVersion: number, askCount = 0) => ({
  data_version: dataVersion,
  plan_run_id: null,
  ask_count: askCount,
  safe_applied_last_min: 0,
  last_plan_at: null,
  worker_ok: true,
});

function setup() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const wrap = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  return { client, wrap };
}

afterEach(() => {
  vi.useRealTimers();
});

describe("pollInterval", () => {
  const now = 1_000_000;

  it("polls every 5 s while visible", () => {
    expect(pollInterval(true, 0, now)).toBe(LIVE_INTERVAL_MS);
    expect(LIVE_INTERVAL_MS).toBe(5_000);
  });

  it("polls every second inside the burst window", () => {
    expect(pollInterval(true, now + BURST_WINDOW_MS, now)).toBe(BURST_INTERVAL_MS);
    expect(BURST_INTERVAL_MS).toBe(1_000);
    // ...and falls back to the slow rate once the window closes.
    expect(pollInterval(true, now - 1, now)).toBe(LIVE_INTERVAL_MS);
  });

  it("does not poll a hidden tab", () => {
    expect(pollInterval(false, now + BURST_WINDOW_MS, now)).toBe(false);
  });
});

describe("useLiveVersion", () => {
  it("invalidates the derived reads when data_version changes", async () => {
    vi.useFakeTimers();
    const { client, wrap } = setup();
    let calls = 0;

    server.use(
      http.get("/api/v1/version", () => {
        calls += 1;
        return HttpResponse.json(version(calls === 1 ? 1 : 2));
      }),
    );

    // A cached week and task list, which the bump must invalidate.
    client.setQueryData(qk.week("2026-12-14"), { days: [] });
    client.setQueryData(qk.tasks(), { items: [] });
    const before = client.getQueryState(qk.week("2026-12-14"))?.dataUpdatedAt;

    renderHook(() => useLiveVersion(), { wrapper: wrap });

    // Flush the first fetch's microtasks; fake timers mean `waitFor` would hang.
    await vi.advanceTimersByTimeAsync(0);
    expect(calls).toBe(1);
    expect(client.getQueryState(qk.week("2026-12-14"))?.dataUpdatedAt).toBe(before);

    // The poll fires; the version moved, so the derived reads are marked stale.
    await vi.advanceTimersByTimeAsync(LIVE_INTERVAL_MS + 10);
    await vi.advanceTimersByTimeAsync(0);

    expect(client.getQueryState(qk.week("2026-12-14"))?.isInvalidated).toBe(true);
    expect(client.getQueryState(qk.tasks())?.isInvalidated).toBe(true);
  });

  it("polls nothing while the tab is hidden", async () => {
    vi.useFakeTimers();
    const { wrap } = setup();
    let calls = 0;
    server.use(
      http.get("/api/v1/version", () => {
        calls += 1;
        return HttpResponse.json(version(1));
      }),
    );

    Object.defineProperty(document, "visibilityState", {
      value: "hidden",
      configurable: true,
    });

    renderHook(() => useLiveVersion(), { wrapper: wrap });
    await vi.advanceTimersByTimeAsync(LIVE_INTERVAL_MS * 3);

    expect(calls).toBe(0);

    Object.defineProperty(document, "visibilityState", {
      value: "visible",
      configurable: true,
    });
  });
});

describe("usePulseOnIncrease", () => {
  it("pulses only on 0 → n", async () => {
    const { result, rerender } = renderHook(({ value }) => usePulseOnIncrease(value, 1_000), {
      initialProps: { value: 0 },
    });

    expect(result.current).toBe(false);

    await act(async () => {
      rerender({ value: 3 });
    });
    expect(result.current).toBe(true);

    // It stops by itself once the moment has passed.
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 1_050));
    });
    expect(result.current).toBe(false);

    // A second increase while already above zero is not the moment that matters.
    await act(async () => {
      rerender({ value: 5 });
    });
    expect(result.current).toBe(false);
  });
});
