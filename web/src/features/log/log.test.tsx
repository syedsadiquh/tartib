import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it } from "vitest";
import { server } from "@/test/msw/server";
import { EngineLogScreen } from "./index";
import { zonedDayStartIso } from "@/lib/time";

const TZ = "Asia/Kolkata";

function item(id: number, overrides: Record<string, unknown> = {}) {
  return {
    id,
    ts: "2026-12-14T09:41:00+05:30",
    rule: "HABIT_COMPRESSED",
    category: "shrink",
    title: "Gym shrank to 2h",
    detail: "Thu was full",
    effect: { from_min: 180, to_min: 120 },
    actor: "engine",
    is_ai: false,
    auto_approved: true,
    undo_token: null,
    ...overrides,
  };
}

function wrap(children: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

let logUrls: string[] = [];
let undoTokens: string[] = [];

beforeEach(() => {
  // jsdom has no IntersectionObserver; the sentinel stays inert in tests
  // (the Load more button is the exercised paging path).
  globalThis.IntersectionObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
    takeRecords() {
      return [];
    }
  } as unknown as typeof IntersectionObserver;
  logUrls = [];
  undoTokens = [];
  server.use(
    http.get("/api/v1/settings", () =>
      HttpResponse.json({ general: { timezone: TZ, week_starts_on: 1 }, meta: {} }),
    ),
    http.get("/api/v1/log", ({ request }) => {
      logUrls.push(request.url);
      const url = new URL(request.url);
      const category = url.searchParams.get("category");
      const items =
        category === "shrink"
          ? [item(1)]
          : [
              item(1),
              item(2, {
                category: "prayer",
                title: "Maghrib at 17:52",
                rule: "PRAYER_PLACED",
                undo_token: "tok-1",
              }),
            ];
      return HttpResponse.json({
        items,
        next_cursor: category ? null : "cursor-2",
        counts_by_category: { shrink: 3, prayer: 1, held: 0 },
      });
    }),
    http.post("/api/v1/undo/:token", ({ params }) => {
      undoTokens.push(String(params.token));
      return HttpResponse.json({});
    }),
  );
});

describe("EngineLogScreen", () => {
  it("renders rows with category badges, markers and counts; filter chips round-trip", async () => {
    render(wrap(<EngineLogScreen />));

    expect((await screen.findAllByText("Gym shrank to 2h")).length).toBeGreaterThan(0);
    expect(screen.getAllByText("MIN SHRINK").length).toBeGreaterThan(0);
    expect(screen.getAllByText("PRAYER").length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: /Shrinks/ })).toHaveTextContent("3");

    fireEvent.click(screen.getByRole("button", { name: /Shrinks/ }));
    await waitFor(() => expect(logUrls.some((u) => u.includes("category=shrink"))).toBe(true));
    await waitFor(() => expect(screen.queryByText("Maghrib at 17:52")).not.toBeInTheDocument());

    // Range params are timezone-aware local midnights, not UTC.
    const from = new URL(logUrls[0] as string).searchParams.get("from") ?? "";
    expect(from.endsWith("Z")).toBe(true);
    expect(from).not.toContain("T00:00:00.000Z");
  });

  it("actor filter sends the server actor param", async () => {
    render(wrap(<EngineLogScreen />));
    await screen.findAllByText("Gym shrank to 2h");
    fireEvent.click(screen.getByRole("button", { name: "Agents", pressed: false }));
    await waitFor(() => expect(logUrls.some((u) => u.includes("actor=agent"))).toBe(true));
  });

  it("Undo button spends the row token", async () => {
    render(wrap(<EngineLogScreen />));
    await screen.findByText("Maghrib at 17:52");
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(undoTokens).toEqual(["tok-1"]));
  });

  it("zonedDayStartIso lands on local midnight", () => {
    expect(zonedDayStartIso("2026-12-14", "Asia/Kolkata")).toBe("2026-12-13T18:30:00.000Z");
    expect(zonedDayStartIso("2026-12-14", "UTC")).toBe("2026-12-14T00:00:00.000Z");
  });
});
