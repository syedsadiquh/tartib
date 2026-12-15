import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it } from "vitest";
import { server } from "@/test/msw/server";
import TodayPage from "./page";

beforeEach(() => {
  window.matchMedia = ((query: string) =>
    ({
      matches: false,
      media: query,
      addEventListener: () => {},
      removeEventListener: () => {},
      addListener: () => {},
      removeListener: () => {},
      dispatchEvent: () => false,
    }) as unknown as MediaQueryList) as typeof window.matchMedia;
  server.use(
    http.get("/api/v1/settings", () =>
      HttpResponse.json({
        meta: [],
        json_schema: {},
        general: { timezone: "Asia/Kolkata", week_starts_on: 1 },
      }),
    ),
    http.get("/api/v1/today", () =>
      HttpResponse.json({
        date: "2026-12-14",
        now: "2026-12-14T09:00:00+05:30",
        stats: { planned_min: 0, done_min: 0, left_min: 0, slack_min: 0 },
        current_block: null,
        next_prayer: null,
        timeline: [],
        habits_today: [],
        engine_notices: [],
        up_next: [],
        plan: { proposed_run_id: null, ask_count: 0, safe_count: 0 },
        flags_count: 0,
        proposals: [],
      }),
    ),
  );
});

describe("Today route", () => {
  it("renders the Today screen's empty state through the route component", async () => {
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });
    render(
      <QueryClientProvider client={client}>
        <TodayPage />
      </QueryClientProvider>,
    );

    expect(await screen.findByText("Nothing planned yet")).toBeInTheDocument();
  });
});
