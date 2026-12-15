"use client";

import Link from "next/link";
import { useState } from "react";
import {
  Button,
  Card,
  EmptyState,
  ErrorState,
  Section,
  Sheet,
  Skeleton,
  formatDuration,
  formatTime,
} from "@/design/components";
import { useSettings, useTimezone } from "@/api/hooks/useMe";
import { useMarkPrayed, useMoveQada } from "@/api/hooks/usePrayerActions";
import { usePrayers, usePrayersWeek } from "@/api/hooks/usePrayers";
import { fmtDay, todayKey } from "@/lib/time";
import { cn } from "@/lib/cn";
import type { components } from "@/api/schema";

export type Prayer = components["schemas"]["PrayerOut"];
type PrayerConfig = {
  name?: string;
  mode?: string;
  fixed_time?: string | null;
  computed_offset_min?: number;
  duration_min?: number;
};

function zonedIso(date: string, time: string, timeZone: string): string {
  const naiveUtc = new Date(`${date}T${time}Z`);
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23",
  }).formatToParts(naiveUtc);
  const get = (t: string) => Number(parts.find((p) => p.type === t)?.value ?? 0);
  const wallAsUtc = Date.UTC(
    get("year"),
    get("month") - 1,
    get("day"),
    get("hour"),
    get("minute"),
    get("second"),
  );
  return new Date(naiveUtc.getTime() - (wallAsUtc - naiveUtc.getTime())).toISOString();
}

function statusText(prayer: Prayer, config: PrayerConfig | undefined, timeZone: string): string {
  if (prayer.state === "prayed") return "done";
  if (prayer.next)
    return `next · in ${formatDuration(prayer.countdown_min ?? 0, { compact: true })}`;
  if (prayer.state === "shifted" && prayer.block) {
    return `moved ${formatTime(prayer.window.start, timeZone)} → ${formatTime(prayer.block.start, timeZone)}`;
  }
  if (prayer.state === "qada") return "missed — stacked after Isha";
  if (config?.mode === "computed")
    return `computed · anchoring at ${formatTime(prayer.anchor, timeZone)}`;
  return "";
}

function tagFor(prayer: Prayer, config: PrayerConfig | undefined): string | null {
  if (prayer.state === "qada") return `qada #${prayer.qada_index ?? 1}`;
  if (prayer.state === "shifted") return "shifted";
  if (config?.mode === "computed") {
    const off = config.computed_offset_min ?? 0;
    return off === 0 ? "computed" : `computed ${off > 0 ? "+" : ""}${off}`;
  }
  if (config?.mode === "fixed") return "fixed";
  return null;
}

/**
 * Prayers (WEB-19, Figma `Tartib — Prayers` 1:8932 desktop / 1:12964 mobile):
 * today's prayers with their statuses, the next-7-days grid, the drift guard,
 * and the mark-prayed / move-qada sheet. Prayer times come from the server;
 * the settings timezone only formats them.
 */
export function PrayersScreen() {
  const timeZone = useTimezone();
  const today = todayKey(timeZone);
  const day = usePrayers(today);
  const week = usePrayersWeek();
  const settings = useSettings();
  const markPrayed = useMarkPrayed();
  const moveQada = useMoveQada();
  const [selected, setSelected] = useState<Prayer | null>(null);
  const [moveTime, setMoveTime] = useState("");

  if (day.isLoading) return <Skeleton lines={6} className="p-4" />;
  if (day.isError || !day.data) {
    return (
      <ErrorState
        title="Prayers did not load"
        message="Today's prayer times couldn't be read from the API."
        onRetry={() => void day.refetch()}
      />
    );
  }

  const prayersSection = ((settings.data ?? {}) as Record<string, unknown>)["prayers"] as
    Record<string, unknown> | undefined;
  const configs = new Map<string, PrayerConfig>(
    (Array.isArray(prayersSection?.["prayers"])
      ? (prayersSection["prayers"] as PrayerConfig[])
      : []
    ).map((c) => [c.name ?? "", c]),
  );
  const locationName = (prayersSection?.["location_name"] as string | null) ?? null;
  const methodId = prayersSection?.["method_id"];
  const precedence = (
    ((settings.data ?? {}) as Record<string, unknown>)["precedence"] as
      Record<string, unknown> | undefined
  )?.["order"] as string[] | undefined;
  const prayersFirst = !precedence || precedence.indexOf("prayers") < precedence.indexOf("tasks");
  const nextPrayer = day.data.prayers.find((p) => p.next) ?? null;
  const drifted = day.data.prayers.filter((p) => p.drift?.drift_flag);
  const ringPct =
    nextPrayer?.countdown_min != null ? Math.min(100, Math.max(0, nextPrayer.countdown_min)) : 0;

  const doMarkPrayed = (prayer: Prayer) =>
    markPrayed.mutate({ prayerId: prayer.id, date: today }, { onSuccess: () => setSelected(null) });
  const doMoveAndPray = (prayer: Prayer) => {
    if (!moveTime) return;
    moveQada.mutate(
      { prayerId: prayer.id, date: today, target: zonedIso(today, moveTime, timeZone) },
      { onSuccess: () => doMarkPrayed(prayer) },
    );
  };

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-4 px-4 py-4 md:px-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-body-sm text-muted">
          Prayers · {locationName ?? "Location not set"} · method {String(methodId ?? "—")} ·{" "}
          {timeZone} ·{" "}
          {prayersFirst ? "0 tasks can overlap" : "tasks may hold a prayer slot (check precedence)"}
        </p>
        <Link href="/settings" className="text-label-md font-medium text-primary hover:underline">
          Edit times
        </Link>
      </div>

      {nextPrayer ? (
        <section
          aria-label="Next prayer"
          className="flex items-center gap-4 rounded-card border border-hairline bg-surface-1 p-4 lg:hidden"
        >
          <svg
            viewBox="0 0 64 64"
            className="size-16 shrink-0 -rotate-90"
            role="img"
            aria-label={`${nextPrayer.label} in ${formatDuration(nextPrayer.countdown_min ?? 0)}`}
          >
            <circle cx="32" cy="32" r="28" fill="none" stroke="var(--hairline)" strokeWidth="5" />
            <circle
              cx="32"
              cy="32"
              r="28"
              fill="none"
              stroke="var(--prayer)"
              strokeWidth="5"
              strokeDasharray={`${(ringPct / 100) * 176} 176`}
              strokeLinecap="round"
            />
          </svg>
          <div>
            <p
              className="text-label-sm font-semibold tracking-[0.6px] uppercase"
              style={{ color: "var(--prayer)" }}
            >
              Next prayer
            </p>
            <p className="text-title-sm text-ink">
              {nextPrayer.label} · {formatTime(nextPrayer.anchor, timeZone)}
            </p>
            <p className="text-body-sm text-muted tabular-nums">
              in {formatDuration(nextPrayer.countdown_min ?? 0)}
            </p>
          </div>
        </section>
      ) : null}

      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_300px]">
        <div className="flex flex-col gap-4">
          <section aria-label="Today's prayers">
            <h2 className="text-label-sm font-semibold tracking-[0.6px] text-muted uppercase">
              Today
            </h2>
            {day.data.prayers.length === 0 ? (
              <EmptyState
                title="No prayers today"
                body="Prayer instances are generated for the planning window; check the location in prayer settings."
              />
            ) : (
              <ul className="mt-1 flex flex-col">
                {day.data.prayers.map((prayer) => {
                  const config = configs.get(prayer.name);
                  const tag = tagFor(prayer, config);
                  return (
                    <li key={prayer.id}>
                      <button
                        type="button"
                        onClick={() => setSelected(prayer)}
                        data-next={prayer.next || undefined}
                        className={cn(
                          "flex w-full items-center justify-between gap-2 border-b border-hairline px-2 py-2 text-left",
                          prayer.next && "rounded-md bg-[var(--prayer-bg)]",
                        )}
                      >
                        <span className="min-w-0">
                          <span className="block truncate text-body-md font-medium text-ink">
                            {prayer.label}
                          </span>
                          <span className="block text-label-sm text-muted">
                            {statusText(prayer, config, timeZone)}
                          </span>
                        </span>
                        <span className="flex shrink-0 items-center gap-2">
                          {tag ? (
                            <span
                              className={cn(
                                "rounded-full px-1.5 py-px text-label-sm",
                                prayer.state === "qada"
                                  ? "border border-dashed border-[var(--prayer)] text-muted"
                                  : "bg-surface-2 text-muted",
                              )}
                            >
                              {tag}
                            </span>
                          ) : null}
                          <span className="font-mono text-mono-md text-ink tabular-nums">
                            {formatTime(prayer.anchor, timeZone)}
                          </span>
                          <span className="text-label-sm text-muted tabular-nums">
                            {config?.duration_min
                              ? formatDuration(config.duration_min, { compact: true })
                              : ""}
                          </span>
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>

          {week.data?.days.length ? (
            <section aria-label="Next 7 days">
              <h2 className="text-label-sm font-semibold tracking-[0.6px] text-muted uppercase">
                Next 7 days
              </h2>
              <div className="mt-1 flex gap-1 overflow-x-auto pb-1">
                {week.data.days.map((d) => (
                  <div
                    key={d.date}
                    className="w-28 shrink-0 rounded-card border border-hairline bg-surface-1 p-2"
                  >
                    <p className="text-label-sm font-semibold text-ink">
                      {fmtDay(d.date, timeZone)}
                    </p>
                    <ul className="mt-1 flex flex-col gap-0.5">
                      {d.prayers.map((p) => (
                        <li
                          key={p.id}
                          className="flex justify-between gap-1.5 text-label-sm text-muted"
                        >
                          <span>{p.label}</span>
                          <span className="tabular-nums">{formatTime(p.anchor, timeZone)}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                ))}
              </div>
            </section>
          ) : null}
        </div>

        <div className="flex flex-col gap-4">
          <Card>
            <Section title="The rule">
              <p className="text-body-sm text-ink">
                Prayers outrank everything except meetings. A prayer that cannot sit in its window
                stacks as qada after Isha — it is never silently dropped.
              </p>
            </Section>
          </Card>

          <Card>
            <Section title="What each prayer is">
              <ul className="flex flex-col gap-1 text-body-sm">
                {[...configs.values()].map((c) => (
                  <li key={c.name} className="flex justify-between">
                    <span className="capitalize text-ink">{c.name}</span>
                    <span className="text-muted">
                      {c.mode === "fixed"
                        ? `fixed ${c.fixed_time?.slice(0, 5) ?? ""}`
                        : `computed ${c.computed_offset_min ? `${c.computed_offset_min > 0 ? "+" : ""}${c.computed_offset_min}m` : ""}`}
                    </span>
                  </li>
                ))}
              </ul>
            </Section>
          </Card>

          <Card>
            <Section title="Drift guard">
              {drifted.length ? (
                <div className="rounded-md border border-warning/40 bg-warning/10 p-2 text-body-sm text-ink">
                  {drifted.map((p) => (
                    <p key={p.id}>
                      {p.label} drifts {p.drift.drift_min != null ? `${p.drift.drift_min}m` : ""}{" "}
                      from the reference{p.drift.source ? ` (${p.drift.source})` : ""}.
                    </p>
                  ))}
                  <Link href="/settings" className="font-medium text-primary hover:underline">
                    Open prayer settings
                  </Link>
                </div>
              ) : (
                <p className="text-body-sm text-muted">No drift beyond the threshold.</p>
              )}
              <p className="mt-2 text-label-sm text-muted">
                {locationName ?? "Location not set"} · method {String(methodId ?? "—")} · {timeZone}
              </p>
            </Section>
          </Card>
        </div>
      </div>

      <Sheet
        open={selected !== null}
        onOpenChange={(o) => {
          if (!o) setSelected(null);
        }}
        title={selected ? selected.label : "Prayer"}
        description={
          selected ? `${formatTime(selected.anchor, timeZone)} · ${selected.state}` : undefined
        }
      >
        {selected ? (
          <div className="flex flex-col gap-4">
            <p className="text-body-sm text-muted">
              {statusText(selected, configs.get(selected.name), timeZone)}
              {selected.window
                ? ` · window ${formatTime(selected.window.start, timeZone)}–${formatTime(selected.window.end, timeZone)}`
                : ""}
            </p>
            {selected.drift?.drift_flag ? (
              <p className="text-body-sm text-warning">
                Drift {selected.drift.drift_min}m from the reference.
              </p>
            ) : null}
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => doMarkPrayed(selected)} loading={markPrayed.isPending}>
                Mark prayed
              </Button>
            </div>
            {selected.state === "qada" ? (
              <div className="flex flex-col gap-2">
                <label className="flex flex-col gap-1">
                  <span className="text-label-sm font-semibold tracking-[0.6px] text-muted uppercase">
                    Move earlier &amp; mark prayed
                  </span>
                  <span className="flex gap-2">
                    <input
                      aria-label="Move qada to time"
                      type="time"
                      value={moveTime}
                      onChange={(e) => setMoveTime(e.target.value)}
                      className="h-9 flex-1 rounded-control border border-hairline bg-surface-2 px-2 text-body-sm text-ink"
                    />
                    <Button
                      variant="secondary"
                      disabled={!moveTime || moveQada.isPending}
                      loading={moveQada.isPending}
                      onClick={() => doMoveAndPray(selected)}
                    >
                      Move &amp; pray
                    </Button>
                  </span>
                </label>
              </div>
            ) : null}
          </div>
        ) : null}
      </Sheet>
    </div>
  );
}
