import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { server } from "@/test/msw/server";
import { AppShell } from "./AppShell";

/**
 * The shell at the two widths the plan names (WEB-03).
 *
 * `matchMedia` is the only thing standing between the two layouts, so the test
 * drives it directly: 390 px is a phone and must show the tab bar and no rail,
 * 1280 px is a desktop and must show the opposite.
 */

const push = vi.fn();
const state = vi.hoisted(() => ({ pathname: "/today" }));

vi.mock("next/navigation", () => ({
  usePathname: () => state.pathname,
  useRouter: () => ({
    push,
    replace: push,
    prefetch: vi.fn(),
    back: vi.fn(),
    forward: vi.fn(),
    refresh: vi.fn(),
  }),
}));

function setViewport(width: number) {
  window.matchMedia = ((query: string) => {
    const min = /min-width:\s*(\d+)px/.exec(query);
    const max = /max-width:\s*(\d+)px/.exec(query);
    const matches = min ? width >= Number(min[1]) : max ? width <= Number(max[1]) : false;
    return {
      matches,
      media: query,
      onchange: null,
      addEventListener: () => {},
      removeEventListener: () => {},
      addListener: () => {},
      removeListener: () => {},
      dispatchEvent: () => false,
    } as unknown as MediaQueryList;
  }) as typeof window.matchMedia;
}

const settings = (order: string[]) => ({
  general: { timezone: "Asia/Kolkata", week_starts_on: 1, theme: "system" },
  precedence: { order },
  meta: [],
  json_schema: {},
});

const today = {
  date: "2026-12-14",
  now: "2026-12-14T09:00:00+05:30",
  stats: {},
  current_block: null,
  next_prayer: null,
  timeline: [],
  habits_today: [],
  engine_notices: [],
  up_next: [],
  plan: { proposed_run_id: null, ask_count: 0, safe_count: 0 },
  flags_count: 0,
  proposals: [],
};

function wrap(children: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

beforeEach(() => {
  state.pathname = "/today";
  server.use(
    http.get("/api/v1/auth/me", () =>
      HttpResponse.json({
        email: "owner@example.com",
        display_name: "Owner",
        has_passkey: true,
        google_connected: true,
      }),
    ),
    http.get("/api/v1/settings", () =>
      HttpResponse.json(
        settings(["meetings", "prayers", "office_hours", "pinned", "habits", "tasks", "backlog"]),
      ),
    ),
    http.get("/api/v1/today", () => HttpResponse.json(today)),
  );
});

afterEach(() => {
  push.mockClear();
});

describe("AppShell at 390px", () => {
  it("renders the tab bar and not the rail", async () => {
    setViewport(390);
    render(wrap(<AppShell>content</AppShell>));

    expect(await screen.findByTestId("tab-bar")).toBeInTheDocument();
    expect(screen.queryByTestId("rail")).not.toBeInTheDocument();
    expect(screen.getByTestId("mobile-shell")).toBeInTheDocument();
    // The five plan destinations, in order.
    const tabs = screen.getAllByRole("link").map((link) => link.textContent);
    expect(tabs.slice(0, 5)).toEqual(["Today", "Week", "Tasks", "Habits", "Prayers"]);
  });
});

describe("AppShell at 1280px", () => {
  it("renders the rail and not the tab bar", async () => {
    setViewport(1280);
    render(wrap(<AppShell>content</AppShell>));

    expect(await screen.findByTestId("rail")).toBeInTheDocument();
    expect(screen.queryByTestId("tab-bar")).not.toBeInTheDocument();
    expect(screen.getByTestId("desktop-shell")).toBeInTheDocument();
    // One flat list, in the frames' order — the design has no group headings.
    const links = screen.getAllByRole("link").map((link) => link.textContent);
    expect(links).toEqual([
      "Today",
      "Week",
      "Tasks",
      "Habits",
      "Prayers",
      "Insights",
      "Engine log",
      "Decisions",
      "Settings",
    ]);
  });

  it("shows the precedence order the settings payload carries", async () => {
    setViewport(1280);
    server.use(
      http.get("/api/v1/settings", () =>
        HttpResponse.json(
          settings(["prayers", "meetings", "office_hours", "pinned", "habits", "tasks", "backlog"]),
        ),
      ),
    );
    render(wrap(<AppShell>content</AppShell>));

    const rail = await screen.findByTestId("precedence-rail");
    const rows = Array.from(rail.querySelectorAll("[data-testid='precedence-row']")).map((row) =>
      row.getAttribute("data-item"),
    );
    expect(rows).toEqual([
      "prayers",
      "meetings",
      "office_hours",
      "pinned",
      "habits",
      "tasks",
      "backlog",
    ]);
  });

  it("highlights the row the current screen is about", async () => {
    setViewport(1280);
    state.pathname = "/tasks";
    render(wrap(<AppShell>content</AppShell>));

    const rail = await screen.findByTestId("precedence-rail");
    const highlighted = rail.querySelector("[data-highlighted='true']");
    expect(highlighted?.getAttribute("data-item")).toBe("tasks");
  });
});

describe("shortcuts", () => {
  it("navigates on g t", async () => {
    setViewport(1280);
    state.pathname = "/week";
    render(wrap(<AppShell>content</AppShell>));

    fireEvent.keyDown(window, { key: "g" });
    fireEvent.keyDown(window, { key: "t" });

    await waitFor(() => expect(push).toHaveBeenCalledWith("/today"));
  });

  it("opens the help sheet on ?", async () => {
    setViewport(1280);
    render(wrap(<AppShell>content</AppShell>));

    fireEvent.keyDown(window, { key: "?" });

    expect(await screen.findByTestId("shortcuts-help")).toBeInTheDocument();
  });

  it("leaves a typed letter alone", async () => {
    setViewport(1280);
    render(wrap(<AppShell>content</AppShell>));

    const input = document.createElement("input");
    document.body.appendChild(input);
    input.focus();

    // `c` inside a field is the letter c, not "open capture".
    fireEvent.keyDown(input, { key: "c" });
    expect(push).not.toHaveBeenCalled();
    input.remove();
  });

  it("opens capture from the header", async () => {
    setViewport(1280);
    render(wrap(<AppShell>content</AppShell>));

    fireEvent.click(await screen.findByRole("button", { name: "Capture" }));
    expect(push).toHaveBeenCalledWith("/today?capture=1");
  });
});
