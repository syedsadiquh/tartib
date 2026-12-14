import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it } from "vitest";
import { server } from "@/test/msw/server";
import { PrayersScreen } from "./index";

function prayer(overrides: Record<string, unknown> = {}) {
  return {
    id: "p-dhuhr",
    name: "dhuhr",
    label: "Dhuhr",
    anchor: "2026-12-14T12:20:00+05:30",
    window: { start: "2026-12-14T12:20:00+05:30", end: "2026-12-14T13:20:00+05:30" },
    block: { start: "2026-12-14T12:20:00+05:30", end: "2026-12-14T12:50:00+05:30" },
    state: "normal",
    qada_index: null,
    drift: { source: null, reference_at: null, drift_min: null, drift_flag: false, flags: [] },
    next: true,
    countdown_min: 150,
    rule: "prayer.placed",
    ...overrides,
  };
}

const today = {
  date: "2026-12-14",
  prayers: [
    prayer({
      id: "p-fajr",
      name: "fajr",
      label: "Fajr",
      state: "prayed",
      next: false,
      countdown_min: null,
    }),
    prayer({}),
    prayer({
      id: "p-asr",
      name: "asr",
      label: "Asr",
      anchor: "2026-12-14T15:35:00+05:30",
      state: "qada",
      qada_index: 1,
      next: false,
      countdown_min: null,
      drift: {
        source: "reference",
        reference_at: null,
        drift_min: 14,
        drift_flag: true,
        flags: [],
      },
    }),
  ],
  flags: [],
};

let prayedCalls: string[] = [];

function wrap(children: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

beforeEach(() => {
  prayedCalls = [];
  window.matchMedia = ((query: string) =>
    ({
      matches: false,
      media: query,
      addEventListener: () => {},
      removeEventListener: () => {},
      addListener: () => {},
      dispatchEvent: () => false,
    }) as unknown as MediaQueryList) as typeof window.matchMedia;
  server.use(
    http.get("/api/v1/settings", () =>
      HttpResponse.json({
        meta: [],
        json_schema: {},
        general: { timezone: "Asia/Kolkata", week_starts_on: 1 },
        precedence: { order: ["meetings", "prayers", "tasks"] },
        prayers: {
          location_name: "Rairangpur",
          method_id: 3,
          prayers: [
            {
              name: "fajr",
              mode: "fixed",
              fixed_time: "05:15",
              duration_min: 30,
              computed_offset_min: 0,
            },
            {
              name: "dhuhr",
              mode: "fixed",
              fixed_time: "13:00",
              duration_min: 30,
              computed_offset_min: 0,
            },
            {
              name: "asr",
              mode: "fixed",
              fixed_time: "15:35",
              duration_min: 25,
              computed_offset_min: 0,
            },
            {
              name: "maghrib",
              mode: "computed",
              fixed_time: null,
              duration_min: 20,
              computed_offset_min: 0,
            },
          ],
        },
      }),
    ),
    http.get("/api/v1/prayers", () => HttpResponse.json(today)),
    http.get("/api/v1/prayers/week", () => HttpResponse.json({ days: [today] })),
    http.post("/api/v1/prayers/:id/prayed", async ({ params }) => {
      prayedCalls.push(String(params.id));
      return HttpResponse.json({
        undo: { token: "t", label: "Marked prayed", expires_at: "2099-01-01T00:00:00Z" },
      });
    }),
    http.post("/api/v1/prayers/:id/move", () =>
      HttpResponse.json({
        undo: { token: "t2", label: "Moved", expires_at: "2099-01-01T00:00:00Z" },
      }),
    ),
  );
});

describe("PrayersScreen", () => {
  it("renders today's prayers with next-prayer status, qada tag and drift warning", async () => {
    render(wrap(<PrayersScreen />));

    expect((await screen.findAllByText("Dhuhr")).length).toBeGreaterThan(0);
    expect(screen.getByText(/next · in 2h30/)).toBeInTheDocument();
    expect(screen.getByText("qada #1")).toBeInTheDocument();
    expect(screen.getByText(/Asr drifts 14m/)).toBeInTheDocument();
    expect(screen.getAllByText(/Rairangpur/).length).toBeGreaterThan(0);
  });

  it("marks a prayer prayed from its sheet", async () => {
    render(wrap(<PrayersScreen />));
    fireEvent.click(await screen.findByRole("button", { name: /Dhuhr/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Mark prayed" }));

    await waitFor(() => expect(prayedCalls).toEqual(["p-dhuhr"]));
  });
});
