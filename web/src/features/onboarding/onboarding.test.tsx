import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { server } from "@/test/msw/server";
import { OnboardingScreen } from "./index";

const push = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push }),
  usePathname: () => "/onboarding",
}));

let steps: Record<string, boolean>;
let stepPosts: unknown[] = [];
let sectionPatches: { section: string; body: unknown }[] = [];
let habitPosts: unknown[] = [];
let planRuns: unknown[] = [];

function stateBody() {
  return { steps, done: Object.values(steps).every(Boolean) };
}

function wrap(children: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

beforeEach(() => {
  push.mockClear();
  steps = { google: false, location: false, office_hours: true, calendars_habits: false };
  stepPosts = [];
  sectionPatches = [];
  habitPosts = [];
  planRuns = [];
  server.use(
    http.get("/api/v1/settings", () =>
      HttpResponse.json({
        general: { timezone: "Asia/Kolkata", week_starts_on: 1, onboarded_steps: steps },
        prayers: {
          location_name: null,
          latitude: null,
          longitude: null,
          method_id: 1,
          madhab: "shafi",
          jummah_overrides_dhuhr: true,
          qada_rule: "after_isha",
          qada_cap_per_day: 2,
          qada_gap_min: 10,
          meeting_gap_min: 5,
          drift_threshold_min: 10,
          prayers: [],
        },
        working_hours: {
          days: {
            "1": { office: null, earliest_block: "06:00:00", latest_block_end: "22:00:00" },
            "2": { office: null, earliest_block: "06:00:00", latest_block_end: "22:00:00" },
            "3": { office: null, earliest_block: "06:00:00", latest_block_end: "22:00:00" },
            "4": { office: null, earliest_block: "06:00:00", latest_block_end: "22:00:00" },
            "5": { office: null, earliest_block: "06:00:00", latest_block_end: "22:00:00" },
            "6": { office: null, earliest_block: "06:00:00", latest_block_end: "22:00:00" },
            "7": { office: null, earliest_block: "06:00:00", latest_block_end: "22:00:00" },
          },
        },
        habit_defaults: {
          min_min: 20,
          compressible: true,
          not_before: "06:00:00",
          not_after: "22:00:00",
          priority_key: "medium",
        },
        meta: { prayers: { version: 2 }, working_hours: { version: 1 } },
      }),
    ),
    http.patch("/api/v1/settings/:section", async ({ params, request }) => {
      sectionPatches.push({ section: String(params.section), body: await request.clone().json() });
      return HttpResponse.json({});
    }),
    http.get("/api/v1/onboarding/state", () => HttpResponse.json(stateBody())),
    http.post("/api/v1/onboarding/step", async ({ request }) => {
      const body = (await request.clone().json()) as { step: string; done: boolean };
      stepPosts.push(body);
      steps[body.step] = body.done;
      return HttpResponse.json(stateBody());
    }),
    http.get("/api/v1/google/status", () =>
      HttpResponse.json({
        connected: false,
        email: null,
        scopes: [],
        status: null,
        redirect_uri: "http://localhost/cb",
      }),
    ),
    http.get("/api/v1/calendars", () => HttpResponse.json([])),
    http.get("/api/v1/calendars/routing", () => HttpResponse.json([])),
    http.get("/api/v1/onboarding/habit-suggestions", () =>
      HttpResponse.json({
        window_days: 14,
        suggestions: [
          {
            name: "Gym",
            weekdays: [1, 3, 5],
            ideal_min: 120,
            min_min: 60,
            not_before: "18:00:00",
            not_after: "21:30:00",
            ideal_time: "19:00:00",
          },
        ],
      }),
    ),
    http.post("/api/v1/habits", async ({ request }) => {
      habitPosts.push(await request.clone().json());
      return HttpResponse.json({ id: "h-new" });
    }),
    http.post("/api/v1/plan/run", async ({ request }) => {
      planRuns.push(await request.clone().json());
      return HttpResponse.json({ id: "run1" });
    }),
  );
});

describe("OnboardingScreen", () => {
  it("resumes at the first incomplete step and Continue marks it done", async () => {
    render(wrap(<OnboardingScreen />));
    expect(await screen.findByRole("heading", { name: "Connect Google" })).toBeInTheDocument();
    expect(screen.getByText(/read-only: import \+ propose/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    await waitFor(() => expect(stepPosts).toEqual([{ step: "google", done: true }]));
    expect(await screen.findByRole("heading", { name: "Location & method" })).toBeInTheDocument();
  });

  it("location step saves coordinates into the prayers section", async () => {
    steps = { google: true, location: false, office_hours: true, calendars_habits: false };
    render(wrap(<OnboardingScreen />));

    fireEvent.change(await screen.findByLabelText("Latitude"), { target: { value: "21.27" } });
    fireEvent.change(screen.getByLabelText("Longitude"), { target: { value: "86.10" } });
    fireEvent.click(screen.getByRole("button", { name: /Save location/ }));

    await waitFor(() => expect(sectionPatches).toHaveLength(1));
    expect(sectionPatches[0]).toMatchObject({
      section: "prayers",
      body: { data: { latitude: 21.27, longitude: 86.1 }, version: 2 },
    });
  });

  it("finish accepts a suggested habit, runs the first plan and opens review", async () => {
    steps = { google: true, location: true, office_hours: true, calendars_habits: false };
    render(wrap(<OnboardingScreen />));

    fireEvent.click(await screen.findByRole("button", { name: "Start this habit" }));
    await waitFor(() => expect(habitPosts).toHaveLength(1));
    expect(habitPosts[0]).toMatchObject({
      name: "Gym",
      ideal_min: 120,
      min_min: 60,
      weekdays: [1, 3, 5],
    });

    fireEvent.click(screen.getByRole("button", { name: /Finish/ }));
    await waitFor(() => expect(stepPosts).toEqual([{ step: "calendars_habits", done: true }]));
    await waitFor(() => expect(planRuns).toEqual([{ drop_hints: false }]));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/week?review=1"));
  });
});
