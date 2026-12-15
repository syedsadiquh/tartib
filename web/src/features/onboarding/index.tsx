"use client";

import { useState } from "react";
import { Check, MapPin } from "lucide-react";
import { Button, ErrorState, Skeleton, formatDuration } from "@/design/components";
import {
  ONBOARDING_STEPS,
  useHabitSuggestions,
  useMarkOnboardingStep,
  useOnboardingState,
  type HabitSuggestion,
  type OnboardingStep,
} from "@/api/hooks/useOnboarding";
import {
  useGoogleConnectUrl,
  useGoogleStatus,
  usePatchCalendar,
  useRoutingTable,
} from "@/api/hooks/useSettingsAdmin";
import { useCalendars } from "@/api/hooks/useCapture";
import { useCreateHabit } from "@/api/hooks/useHabitActions";
import { useRunPlan } from "@/api/hooks/usePlanActions";
import { readSection, usePatchSettingsSection, useSettings } from "@/api/hooks/useMe";
import { useNavigate } from "@/shell/useNavigate";
import { cn } from "@/lib/cn";
import {
  Banner,
  FieldGrid,
  NumberField,
  SelectField,
  TextField,
  TimeField,
} from "@/features/settings/fields";

const STEP_LABELS: Record<OnboardingStep, string> = {
  google: "Connect Google",
  location: "Location & method",
  office_hours: "Office hours",
  calendars_habits: "Calendars & seed habits",
};

/**
 * First-run onboarding (WEB-27): four skippable steps, progress stored
 * server-side. First run is read-only — calendars are ticked, recurring
 * series are proposed as habits, and nothing writes to Google Calendar
 * until the first plan is reviewed after Finish.
 */
export function OnboardingScreen() {
  const state = useOnboardingState();
  const [stepIndex, setStepIndex] = useState<number | null>(null);

  if (state.isLoading) return <Skeleton lines={8} className="p-4" />;
  if (state.isError || !state.data) {
    return (
      <ErrorState
        title="Onboarding did not load"
        message="Your first-run progress could not be read."
        onRetry={() => void state.refetch()}
      />
    );
  }

  const firstIncomplete = ONBOARDING_STEPS.findIndex((s) => !state.data.steps[s]);
  const current = stepIndex ?? (firstIncomplete === -1 ? 0 : firstIncomplete);
  const step = ONBOARDING_STEPS[current]!;

  return (
    <div className="mx-auto w-full max-w-2xl p-4">
      <h1 className="text-title-lg font-semibold text-ink">Welcome to Tartib</h1>
      <Banner>
        First run is read-only: import + propose. No writes until you see the first plan.
      </Banner>

      <ol className="mt-4 flex flex-wrap gap-1" aria-label="Onboarding steps">
        {ONBOARDING_STEPS.map((s, i) => {
          const done = Boolean(state.data.steps[s]);
          const active = i === current;
          return (
            <li key={s}>
              <button
                type="button"
                aria-current={active ? "step" : undefined}
                onClick={() => setStepIndex(i)}
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-label-md font-medium",
                  active ? "bg-primary text-on-primary" : "bg-surface-2 text-muted hover:text-ink",
                )}
              >
                {done ? (
                  <Check aria-hidden className="size-3.5 text-success" />
                ) : (
                  <span className="tabular-nums">{i + 1}</span>
                )}
                {STEP_LABELS[s]}
              </button>
            </li>
          );
        })}
      </ol>

      <div className="mt-4">
        {step === "google" ? <GoogleStep /> : null}
        {step === "location" ? <LocationStep /> : null}
        {step === "office_hours" ? <OfficeHoursStep /> : null}
        {step === "calendars_habits" ? <CalendarsHabitsStep /> : null}
      </div>

      <StepFooter step={step} current={current} onStep={setStepIndex} />
    </div>
  );
}

function StepFooter({
  step,
  current,
  onStep,
}: {
  step: OnboardingStep;
  current: number;
  onStep: (index: number) => void;
}) {
  const mark = useMarkOnboardingStep();
  const navigate = useNavigate();
  const runPlan = useRunPlan();
  const [error, setError] = useState<string | null>(null);
  const isLast = current === ONBOARDING_STEPS.length - 1;

  const advance = (done: boolean) => {
    setError(null);
    mark.mutate(
      { step, done },
      {
        onSuccess: (result) => {
          if (isLast) {
            runPlan.mutate(undefined, {
              onSuccess: () => navigate("/week?review=1"),
              onError: () => navigate("/week"),
            });
          } else if (!result.done) {
            onStep(current + 1);
          } else {
            navigate("/today");
          }
        },
        onError: () => setError("Could not save this step — try again."),
      },
    );
  };

  return (
    <div className="mt-6 flex items-center justify-between border-t border-hairline pt-3">
      <span className="text-body-sm text-muted">
        Step {current + 1} of {ONBOARDING_STEPS.length} · skippable — change anything later in
        Settings.
      </span>
      {error ? (
        <span role="alert" className="text-body-sm text-danger">
          {error}
        </span>
      ) : null}
      <span className="flex gap-2">
        {current > 0 ? (
          <Button size="sm" variant="ghost" onClick={() => onStep(current - 1)}>
            Back
          </Button>
        ) : null}
        <Button
          size="sm"
          variant="secondary"
          disabled={mark.isPending}
          onClick={() => advance(true)}
        >
          Skip for now
        </Button>
        <Button
          size="sm"
          disabled={mark.isPending || runPlan.isPending}
          onClick={() => advance(true)}
        >
          {isLast ? "Finish — plan my week" : "Continue"}
        </Button>
      </span>
    </div>
  );
}

function GoogleStep() {
  const status = useGoogleStatus();
  const connect = useGoogleConnectUrl();
  return (
    <section aria-label="Connect Google">
      <h2 className="text-title-md font-semibold text-ink">Connect Google</h2>
      <p className="mt-1 text-body-sm text-muted">
        Tartib reads your calendars and writes proposed blocks back — only after you apply a plan.
      </p>
      {status.isLoading ? <Skeleton lines={3} className="mt-3" /> : null}
      {status.data ? (
        <div className="mt-3 rounded-card border border-hairline p-3">
          <p className="text-body-md text-ink">
            {status.data.connected
              ? `Connected as ${status.data.email ?? "your Google account"}`
              : "Not connected yet"}
          </p>
          <Button
            size="sm"
            className="mt-2"
            disabled={connect.isPending}
            onClick={() =>
              connect.mutate(undefined, {
                onSuccess: (result) => {
                  const url = (result as { url?: string })?.url;
                  if (url) window.location.href = url;
                },
              })
            }
          >
            {status.data.connected ? "Re-authorize Google" : "Connect Google"}
          </Button>
          {connect.isError ? (
            <p role="alert" className="mt-2 text-body-sm text-danger">
              Could not start Google sign-in. Add the client ID and secret in Settings → Google
              account first.
            </p>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}

function LocationStep() {
  const settings = useSettings();
  const patch = usePatchSettingsSection();
  const prayers = readSection(settings.data, "prayers").data;
  const [name, setName] = useState(
    typeof prayers["location_name"] === "string" ? prayers["location_name"] : "",
  );
  const [lat, setLat] = useState(
    typeof prayers["latitude"] === "number" ? String(prayers["latitude"]) : "",
  );
  const [lon, setLon] = useState(
    typeof prayers["longitude"] === "number" ? String(prayers["longitude"]) : "",
  );
  const [methodId, setMethodId] = useState(
    typeof prayers["method_id"] === "number" ? String(prayers["method_id"]) : "",
  );
  const [madhab, setMadhab] = useState(
    typeof prayers["madhab"] === "string" ? prayers["madhab"] : "shafi",
  );
  const [geoError, setGeoError] = useState<string | null>(null);
  const hasLocation = lat.trim() !== "" && lon.trim() !== "";

  const save = () => {
    patch.mutate({
      section: "prayers",
      data: {
        ...prayers,
        location_name: name || null,
        latitude: lat ? Number(lat) : null,
        longitude: lon ? Number(lon) : null,
        method_id: methodId ? Number(methodId) : prayers["method_id"],
        madhab,
      },
      version: readSection(settings.data, "prayers").version,
    });
  };

  const useMyLocation = () => {
    setGeoError(null);
    if (!("geolocation" in navigator)) {
      setGeoError("Geolocation is not available in this browser — enter coordinates by hand.");
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setLat(pos.coords.latitude.toFixed(4));
        setLon(pos.coords.longitude.toFixed(4));
      },
      () => setGeoError("Location permission was declined — enter coordinates by hand."),
    );
  };

  return (
    <section aria-label="Location and prayer method">
      <h2 className="text-title-md font-semibold text-ink">Location &amp; method</h2>
      <p className="mt-1 text-body-sm text-muted">
        Computed prayers need your mosque&apos;s location. Fixed-time prayers do not — skip if you
        set every prayer by hand in Settings.
      </p>
      <div className="mt-3 flex flex-col gap-3">
        <FieldGrid>
          <TextField label="Location name" value={name} onSave={setName} hint="e.g. Rairangpur" />
          <div className="flex flex-col gap-1">
            <span className="text-label-sm font-semibold tracking-[0.6px] text-muted uppercase">
              Coordinates
            </span>
            <div className="flex gap-2">
              <input
                aria-label="Latitude"
                className="h-9 w-full rounded-control border border-hairline bg-surface-2 px-2 text-body-sm text-ink"
                value={lat}
                placeholder="Latitude"
                onChange={(e) => setLat(e.target.value)}
              />
              <input
                aria-label="Longitude"
                className="h-9 w-full rounded-control border border-hairline bg-surface-2 px-2 text-body-sm text-ink"
                value={lon}
                placeholder="Longitude"
                onChange={(e) => setLon(e.target.value)}
              />
            </div>
          </div>
          <NumberField
            label="Calculation method (id)"
            value={methodId ? Number(methodId) : 0}
            onSave={(v) => setMethodId(String(v))}
            hint="Seeded default (Karachi) unless you change it in Prayers settings."
          />
          <SelectField
            label="Madhab"
            value={madhab}
            options={[
              { value: "shafi", label: "Shafi'i" },
              { value: "hanafi", label: "Hanafi" },
            ]}
            onSave={(v) => v && setMadhab(v)}
          />
        </FieldGrid>
        <div className="flex items-center gap-2">
          <Button size="sm" variant="secondary" onClick={useMyLocation}>
            <MapPin aria-hidden className="mr-1 size-3.5" /> Use my location
          </Button>
          <span className="text-body-sm text-muted">
            {hasLocation
              ? "Location filled — Save stores it, Continue moves on."
              : "No location yet."}
          </span>
        </div>
        {geoError ? (
          <p role="alert" className="text-body-sm text-danger">
            {geoError}
          </p>
        ) : null}
        <div>
          <Button
            size="sm"
            variant="secondary"
            disabled={!hasLocation || patch.isPending}
            onClick={save}
          >
            Save location &amp; method
          </Button>
          {patch.isSuccess ? <span className="ml-2 text-body-sm text-success">Saved.</span> : null}
        </div>
      </div>
    </section>
  );
}

const WEEKDAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function OfficeHoursStep() {
  const settings = useSettings();
  const patch = usePatchSettingsSection();
  const { data, version } = readSection(settings.data, "working_hours");
  const days =
    (data["days"] as
      | Record<
          string,
          {
            office: { start: string; end: string } | null;
            earliest_block: string;
            latest_block_end: string;
          }
        >
      | undefined) ?? {};
  const [draft, setDraft] = useState<
    Record<
      string,
      {
        office: { start: string; end: string } | null;
        earliest_block: string;
        latest_block_end: string;
      }
    >
  >(days);

  const save = () =>
    patch.mutate({ section: "working_hours", data: { ...data, days: draft }, version });

  return (
    <section aria-label="Office hours">
      <h2 className="text-title-md font-semibold text-ink">Office hours</h2>
      <p className="mt-1 text-body-sm text-muted">
        Quick per-weekday windows. Unticked days have no office — blocks can land all day.
      </p>
      <div className="mt-3 flex flex-col gap-2">
        {WEEKDAY_LABELS.map((label, i) => {
          const key = String(i + 1);
          const day = draft[key];
          if (!day) return null;
          return (
            <fieldset
              key={key}
              className="flex flex-wrap items-end gap-3 rounded-card border border-hairline p-3"
            >
              <legend className="px-1 text-body-sm font-semibold text-ink">{label}</legend>
              <label className="flex items-center gap-2 text-body-sm text-ink">
                <input
                  type="checkbox"
                  aria-label={`${label} has office hours`}
                  checked={day.office != null}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      [key]: {
                        ...day,
                        office: e.target.checked ? { start: "10:00:00", end: "18:30:00" } : null,
                      },
                    })
                  }
                />
                Office
              </label>
              {day.office ? (
                <>
                  <TimeField
                    label={`${label} office start`}
                    value={day.office.start}
                    onSave={(v) =>
                      setDraft({
                        ...draft,
                        [key]: {
                          ...day,
                          office: { start: v, end: day.office?.end ?? "18:30:00" },
                        },
                      })
                    }
                  />
                  <TimeField
                    label={`${label} office end`}
                    value={day.office.end}
                    onSave={(v) =>
                      setDraft({
                        ...draft,
                        [key]: {
                          ...day,
                          office: { start: day.office?.start ?? "10:00:00", end: v },
                        },
                      })
                    }
                  />
                </>
              ) : (
                <span className="text-body-sm text-muted">No office</span>
              )}
            </fieldset>
          );
        })}
      </div>
      <Button
        size="sm"
        variant="secondary"
        className="mt-3"
        disabled={patch.isPending}
        onClick={save}
      >
        Save office hours
      </Button>
      {patch.isSuccess ? <span className="ml-2 text-body-sm text-success">Saved.</span> : null}
    </section>
  );
}

function CalendarsHabitsStep() {
  const calendars = useCalendars();
  const routing = useRoutingTable();
  const patchCalendar = usePatchCalendar();
  const suggestions = useHabitSuggestions(true);
  const createHabit = useCreateHabit();
  const settings = useSettings();
  const [accepted, setAccepted] = useState<Set<string>>(new Set());
  const [edits, setEdits] = useState<Record<string, { ideal_min: number; min_min: number }>>({});
  const habitDefaults = readSection(settings.data, "habit_defaults").data;
  const routingRows = (routing.data ?? []).filter(
    (r) => r.kind === "prayers" || r.kind === "habits",
  );

  const accept = (s: HabitSuggestion) => {
    const edit = edits[s.name] ?? { ideal_min: s.ideal_min, min_min: s.min_min };
    createHabit.mutate(
      {
        name: s.name,
        weekdays: s.weekdays,
        ideal_min: edit.ideal_min,
        min_min: edit.min_min,
        not_before: s.not_before,
        not_after: s.not_after,
        ideal_time: s.ideal_time,
        priority_key:
          typeof habitDefaults["priority_key"] === "string" ? habitDefaults["priority_key"] : null,
      },
      { onSuccess: () => setAccepted((prev) => new Set(prev).add(s.name)) },
    );
  };

  return (
    <section aria-label="Calendars and seed habits">
      <h2 className="text-title-md font-semibold text-ink">Calendars &amp; seed habits</h2>
      <p className="mt-1 text-body-sm text-muted">
        Tick which calendars Tartib may read meetings from and write blocks to. Recurring series
        already on your calendars are proposed as habits — nothing is created until you accept one.
      </p>

      <div className="mt-3 flex flex-col gap-2">
        {(Array.isArray(calendars.data) ? calendars.data : []).map((c) => (
          <div key={c.id} className="rounded-card border border-hairline px-3 py-2">
            <p className="flex items-center gap-2 text-body-md font-medium text-ink">
              <span
                aria-hidden
                className="size-3 rounded-full"
                style={{ backgroundColor: c.color }}
              />
              {c.summary}
            </p>
            <div className="mt-1 flex flex-wrap gap-x-4">
              <label className="flex items-center gap-1.5 text-body-sm text-ink">
                <input
                  type="checkbox"
                  aria-label={`${c.summary} read meetings`}
                  checked={c.read_meetings}
                  onChange={(e) =>
                    patchCalendar.mutate({
                      calendarId: c.id,
                      body: { read_meetings: e.target.checked },
                    })
                  }
                />
                Read meetings
              </label>
              <label className="flex items-center gap-1.5 text-body-sm text-ink">
                <input
                  type="checkbox"
                  aria-label={`${c.summary} writable`}
                  checked={c.writable}
                  onChange={(e) =>
                    patchCalendar.mutate({ calendarId: c.id, body: { writable: e.target.checked } })
                  }
                />
                Writable
              </label>
            </div>
          </div>
        ))}
        {!calendars.isLoading &&
        (Array.isArray(calendars.data) ? calendars.data.length : 0) === 0 ? (
          <p className="text-body-sm text-muted">
            No calendars found yet — connect Google in step 1, then come back.
          </p>
        ) : null}
      </div>

      {routingRows.length ? (
        <p className="mt-3 text-body-sm text-muted">
          Routes:{" "}
          {routingRows.map((r) => `${r.label} → ${r.calendar_name ?? "unrouted"}`).join(" · ")}
          <span className="block text-label-sm">
            Adjust routes anytime in Settings → Calendars.
          </span>
        </p>
      ) : null}

      <div className="mt-4">
        <h3 className="text-title-sm font-semibold text-ink">Habits hiding in your calendar</h3>
        {suggestions.isLoading ? <Skeleton lines={3} className="mt-2" /> : null}
        {suggestions.isError ? (
          <p className="mt-2 text-body-sm text-muted">
            No suggestions available — connect a calendar with recurring events.
          </p>
        ) : null}
        <div className="mt-2 flex flex-col gap-2">
          {(suggestions.data?.suggestions ?? []).map((s) => {
            const edit = edits[s.name] ?? { ideal_min: s.ideal_min, min_min: s.min_min };
            const done = accepted.has(s.name);
            return (
              <div key={s.name} className="rounded-card border border-hairline px-3 py-2">
                <p className="text-body-md font-medium text-ink">
                  {s.name}{" "}
                  <span className="text-body-sm font-normal text-muted">
                    {s.weekdays.map((d) => WEEKDAY_LABELS[d - 1]).join(" · ")} ·{" "}
                    {formatDuration(s.ideal_min, { compact: true })} · {s.not_before.slice(0, 5)}–
                    {s.not_after.slice(0, 5)}
                  </span>
                </p>
                <div className="mt-2 flex flex-wrap items-end gap-3">
                  <NumberField
                    label="Ideal (minutes)"
                    value={edit.ideal_min}
                    min={1}
                    onSave={(v) => setEdits((e) => ({ ...e, [s.name]: { ...edit, ideal_min: v } }))}
                  />
                  <NumberField
                    label="Minimum (minutes)"
                    value={edit.min_min}
                    min={1}
                    onSave={(v) => setEdits((e) => ({ ...e, [s.name]: { ...edit, min_min: v } }))}
                  />
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={done || createHabit.isPending}
                    onClick={() => accept(s)}
                  >
                    {done ? "Added ✓" : "Start this habit"}
                  </Button>
                </div>
              </div>
            );
          })}
          {!suggestions.isLoading && (suggestions.data?.suggestions.length ?? 0) === 0 ? (
            <p className="text-body-sm text-muted">
              No recurring series detected yet. Habits can be added anytime from the Habits screen.
            </p>
          ) : null}
        </div>
      </div>
    </section>
  );
}
