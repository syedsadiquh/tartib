"use client";

import { useMemo, useState } from "react";
import { Button, EmptyState, ErrorState, Skeleton, formatDuration } from "@/design/components";
import { useSettings, useTimezone, useWeekStartsOn } from "@/api/hooks/useMe";
import { useWeek } from "@/api/hooks/useSchedule";
import { useTasks } from "@/api/hooks/useTasks";
import { useLogProgress } from "@/api/hooks/useTaskActions";
import { usePlacementProgress } from "@/api/hooks/usePlacementActions";
import { BlockCard, type Block } from "@/features/today/components/BlockCard";
import { BlockDrawer } from "@/features/today/components/BlockDrawer";
import { fmtDay, startOfWeek, todayKey } from "@/lib/time";
import { cn } from "@/lib/cn";

const PX_PER_MIN = 0.8;

function addDays(key: string, days: number): string {
  const date = new Date(`${key}T12:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

function minutesOfDay(iso: string, timeZone: string): number {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone,
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(new Date(iso));
  const hour = Number(parts.find((p) => p.type === "hour")?.value ?? 0);
  const minute = Number(parts.find((p) => p.type === "minute")?.value ?? 0);
  return hour * 60 + minute;
}

function timeToMinutes(value: string | null | undefined, fallback: number): number {
  if (!value) return fallback;
  const [h, m] = value.split(":").map(Number);
  return Number.isFinite(h) ? h! * 60 + (m ?? 0) : fallback;
}

/**
 * Week grid, desktop (WEB-11 first slice, Figma `Tartib — Week` 1:7419):
 * seven day columns from the settings week start, office-hours shading,
 * per-day done/deadline/overload headers, blocks positioned by time, and the
 * unscheduled tray. Drag-to-pin lands in the next slice of this package;
 * clicking a block opens the shared BlockDrawer today.
 */
export function WeekScreen() {
  const timeZone = useTimezone();
  const weekStartsOn = useWeekStartsOn();
  const settings = useSettings();
  const trayTasks = useTasks({ tab: "inbox" });
  const progress = usePlacementProgress();
  const logProgress = useLogProgress();
  const [offsetWeeks, setOffsetWeeks] = useState(0);
  const [selected, setSelected] = useState<Block | null>(null);

  const today = todayKey(timeZone);
  const from = useMemo(() => {
    const base = startOfWeek(today, weekStartsOn, timeZone);
    return addDays(base, offsetWeeks * 7);
  }, [today, weekStartsOn, timeZone, offsetWeeks]);
  const week = useWeek(from);

  const workingDays = ((settings.data ?? {}) as Record<string, unknown>)["working_hours"] as
    | {
        days?: Record<
          string,
          {
            office?: { start?: string; end?: string } | null;
            earliest_block?: string;
            latest_block_end?: string;
          }
        >;
      }
    | undefined;

  const range = useMemo(() => {
    let start = 5 * 60;
    let end = 22 * 60;
    for (const day of week.data?.days ?? []) {
      const iso = ((new Date(`${day.date}T12:00:00Z`).getUTCDay() + 6) % 7) + 1;
      const hours = workingDays?.days?.[String(iso)];
      start = Math.min(start, timeToMinutes(hours?.earliest_block, start));
      end = Math.max(end, timeToMinutes(hours?.latest_block_end, end));
      for (const block of day.blocks) {
        start = Math.min(start, minutesOfDay(block.start, timeZone));
        end = Math.max(end, minutesOfDay(block.end, timeZone));
      }
    }
    return { start, end };
  }, [week.data, workingDays, timeZone]);

  if (week.isLoading) return <Skeleton lines={8} className="p-4" />;
  if (week.isError || !week.data) {
    return (
      <ErrorState
        title="Week did not load"
        message="The week view couldn't be read from the API. Nothing was changed — this is only the read failing."
        onRetry={() => void week.refetch()}
      />
    );
  }

  const totalMinutes = Math.max(60, range.end - range.start);
  const hourMarks = [];
  for (let m = Math.ceil(range.start / 60) * 60; m <= range.end; m += 60) hourMarks.push(m);

  return (
    <div className="flex w-full flex-col gap-3 px-4 py-4 md:px-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <Button
            size="sm"
            variant="secondary"
            onClick={() => setOffsetWeeks((w) => w - 1)}
            aria-label="Previous week"
          >
            ←
          </Button>
          <Button
            size="sm"
            variant="secondary"
            onClick={() => setOffsetWeeks((w) => w + 1)}
            aria-label="Next week"
          >
            →
          </Button>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => setOffsetWeeks(0)}
            disabled={offsetWeeks === 0}
          >
            This week
          </Button>
          <span className="text-body-sm text-muted">
            {fmtDay(from, timeZone)} · {formatDuration(week.data.total_planned_min)} planned
          </span>
        </div>
      </div>

      <div className="flex items-start gap-3">
        <details
          className="sticky top-2 max-h-[calc(100dvh-8rem)] w-44 shrink-0 self-start overflow-y-auto rounded-card border border-hairline bg-surface-1 p-2"
          open
        >
          <summary className="cursor-pointer text-label-sm font-semibold tracking-[0.6px] text-muted uppercase">
            Unscheduled ({trayTasks.data?.items.length ?? 0})
          </summary>
          <ul className="mt-1 flex flex-col gap-1">
            {(trayTasks.data?.items ?? []).map((task) => (
              <li key={task.id} className="rounded-md bg-surface-2 px-2 py-1 text-body-sm">
                <span className="block truncate text-ink">{task.title}</span>
                <span className="text-label-sm text-muted tabular-nums">
                  {task.remaining_min != null
                    ? formatDuration(task.remaining_min, { compact: true })
                    : "no est"}{" "}
                  left
                </span>
              </li>
            ))}
            {trayTasks.isLoading ? <li className="text-label-sm text-muted">Loading…</li> : null}
          </ul>
        </details>

        <div className="min-w-0 flex-1 overflow-x-auto">
          {week.data.days.every((d) => d.blocks.length === 0) ? (
            <EmptyState
              title="Nothing planned this week"
              body="The grid is empty. Capture a task or drag one from the unscheduled tray once dragging lands."
            />
          ) : (
            <div className="flex min-w-[760px] gap-1">
              <div
                aria-hidden
                className="relative w-10 shrink-0 text-right text-label-sm text-muted tabular-nums"
                style={{ height: totalMinutes * PX_PER_MIN }}
              >
                {hourMarks.map((m) => (
                  <span
                    key={m}
                    className="absolute right-0"
                    style={{ top: (m - range.start) * PX_PER_MIN }}
                  >
                    {`${String(Math.floor(m / 60)).padStart(2, "0")}:00`}
                  </span>
                ))}
              </div>
              {week.data.days.map((day) => {
                const iso = ((new Date(`${day.date}T12:00:00Z`).getUTCDay() + 6) % 7) + 1;
                const office = workingDays?.days?.[String(iso)]?.office;
                const overloadValues = day.overload ? Object.values(day.overload) : [];
                const shortMin = overloadValues.length
                  ? Math.max(...overloadValues.map(Number))
                  : 0;
                return (
                  <section
                    key={day.date}
                    aria-label={fmtDay(day.date, timeZone)}
                    className="min-w-0 flex-1"
                  >
                    <header className="border-b border-hairline pb-1">
                      <p
                        className={cn(
                          "truncate text-body-sm font-semibold",
                          day.date === today ? "text-primary" : "text-ink",
                        )}
                      >
                        {fmtDay(day.date, timeZone)}
                      </p>
                      <p className="text-label-sm text-muted tabular-nums">
                        {formatDuration(day.done_min, { compact: true })} done
                        {day.deadlines ? ` · ${day.deadlines} due` : ""}
                      </p>
                      {shortMin > 0 ? (
                        <p
                          className="truncate text-label-sm font-semibold whitespace-nowrap text-danger"
                          title={`Flagged: ${formatDuration(shortMin, { compact: true })} short`}
                        >
                          FLAGGED: {formatDuration(shortMin, { compact: true })}
                        </p>
                      ) : null}
                    </header>
                    <div
                      data-day={day.date}
                      className="relative border-r border-hairline"
                      style={{ height: totalMinutes * PX_PER_MIN }}
                    >
                      {office?.start && office?.end ? (
                        <div
                          aria-hidden
                          className="absolute inset-x-0 bg-surface-2/70"
                          style={{
                            top:
                              (timeToMinutes(office.start, range.start) - range.start) * PX_PER_MIN,
                            height: Math.max(
                              0,
                              (timeToMinutes(office.end, range.end) -
                                timeToMinutes(office.start, range.start)) *
                                PX_PER_MIN,
                            ),
                          }}
                        />
                      ) : null}
                      {day.blocks.map((block) => {
                        const top =
                          (Math.max(range.start, minutesOfDay(block.start, timeZone)) -
                            range.start) *
                          PX_PER_MIN;
                        const height = Math.max(
                          38,
                          (minutesOfDay(block.end, timeZone) -
                            minutesOfDay(block.start, timeZone)) *
                            PX_PER_MIN,
                        );
                        return (
                          <div
                            key={block.id}
                            className="absolute inset-x-0.5 z-10 overflow-hidden"
                            style={{ top, height }}
                          >
                            <BlockCard
                              block={block}
                              timeZone={timeZone}
                              onOpen={setSelected}
                              className="h-full rounded-md"
                            />
                          </div>
                        );
                      })}
                    </div>
                  </section>
                );
              })}
            </div>
          )}
        </div>
      </div>

      <BlockDrawer
        block={selected}
        timeZone={timeZone}
        open={selected !== null}
        onClose={() => setSelected(null)}
        onProgress={(block, minutes) => progress.mutate({ placementId: block.id, minutes })}
        onDone={(block) => logProgress.mutate({ taskId: block.ref_id, done: true })}
      />
    </div>
  );
}
