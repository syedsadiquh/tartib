"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  DndContext,
  PointerSensor,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors,
  type DragEndEvent,
  type DragOverEvent,
} from "@dnd-kit/core";
import {
  Button,
  EmptyState,
  ErrorState,
  Popover,
  Skeleton,
  formatDuration,
} from "@/design/components";
import { useSettings, useTimezone, useWeekStartsOn } from "@/api/hooks/useMe";
import { useWeek } from "@/api/hooks/useSchedule";
import { useTasks } from "@/api/hooks/useTasks";
import { useLogProgress } from "@/api/hooks/useTaskActions";
import { useDeferTask } from "@/api/hooks/useDeferTask";
import { useLogHabit, useSkipHabit } from "@/api/hooks/useHabitActions";
import {
  useCreatePlacement,
  useMovePlacement,
  usePlacementProgress,
  useUnpinPlacement,
} from "@/api/hooks/usePlacementActions";
import { useCurrentPlan } from "@/api/hooks/usePlanActions";
import { ReviewPanel } from "@/features/plan/ReviewPanel";
import { Sheet, Surface, SurfacePanel } from "@/design/components";
import { useBreakpoint } from "@/shell/useBreakpoint";
import { ShellAside, ShellHeaderSubtitle } from "@/shell/ShellSlots";
import { assignLanes, laneStyle, type LaneSlot } from "@/lib/lanes";
import { BlockCard, type Block } from "@/features/today/components/BlockCard";
import { BlockDrawer } from "@/features/today/components/BlockDrawer";
import { BLOCK_STYLES } from "@/design/blockStyles";
import { formatTime } from "@/design/components";
import {
  ProposalGhost,
  ProposalToggle,
  ghostInterval,
  originalInterval,
  useProposalOverlay,
  type Proposal,
} from "@/features/today/components/ProposalGhost";
import { dayKey, fmtDay, startOfWeek, todayKey } from "@/lib/time";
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

export function snapToGrid(minutes: number, grid: number): number {
  if (grid <= 1) return Math.round(minutes);
  return Math.round(minutes / grid) * grid;
}

/** A wall-clock start on `dateKey` at `minutes` past local midnight, as ISO. */
function zonedIsoAt(dateKey: string, minutes: number, timeZone: string): string {
  const hh = String(Math.floor(minutes / 60)).padStart(2, "0");
  const mm = String(minutes % 60).padStart(2, "0");
  const naiveUtc = new Date(`${dateKey}T${hh}:${mm}:00Z`);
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

export function overlapsProtected(
  blocks: Block[],
  startMs: number,
  endMs: number,
  excludeId?: string,
): boolean {
  return blocks.some((b) => {
    if (b.id === excludeId) return false;
    if (b.kind !== "prayer" && b.kind !== "qada") return false;
    return new Date(b.start).getTime() < endMs && startMs < new Date(b.end).getTime();
  });
}

type DragData =
  | { type: "block"; block: Block }
  | { type: "tray"; taskId: string; minutes: number }
  | { type: "ghost"; proposal: Proposal };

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
  const move = useMovePlacement();
  const createPlacement = useCreatePlacement();
  const unpin = useUnpinPlacement();
  const defer = useDeferTask();
  const logHabit = useLogHabit();
  const skipHabit = useSkipHabit();
  const [offsetWeeks, setOffsetWeeks] = useState(0);
  // The review surface is a layout column at ≥768px (Figma Week frame) and a
  // bottom sheet below it. Mounting the sheet on desktop too would let Radix
  // lock body scroll behind a CSS-hidden dialog — the page then cannot scroll.
  const shellMode = useBreakpoint();
  const [selected, setSelected] = useState<Block | null>(null);
  const [overlayOn, toggleOverlay] = useProposalOverlay();
  const [reviewOpen, setReviewOpen] = useState(
    () =>
      typeof window !== "undefined" &&
      new URLSearchParams(window.location.search).get("review") === "1",
  );
  const [overrides, setOverrides] = useState<Record<string, { start: string; end: string }>>({});
  const [overrideNote, setOverrideNote] = useState<string | null>(null);
  const currentPlan = useCurrentPlan();
  const proposedRun =
    currentPlan.data && currentPlan.data.status === "proposed" ? currentPlan.data : null;
  const [dragError, setDragError] = useState<string | null>(null);
  /** A move the API refused (409 — the event is gone, or a protected slot): the
   *  banner is the only place the user learns the block stayed put. */
  const [moveError, setMoveError] = useState<string | null>(null);
  const [overDay, setOverDay] = useState<string | null>(null);
  /** Notion-style drop guide while dragging: the slot the block will land in. */
  const [nowAt, setNowAt] = useState(() => new Date());
  useEffect(() => {
    const id = window.setInterval(() => setNowAt(new Date()), 30_000);
    return () => window.clearInterval(id);
  }, []);
  const [dragGuide, setDragGuide] = useState<{
    date: string;
    startMin: number;
    endMin: number;
    startIso: string;
  } | null>(null);
  const [overInvalid, setOverInvalid] = useState(false);
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 4 } }));

  const blockRules = ((settings.data ?? {}) as Record<string, unknown>)["block_rules"] as
    { slot_granularity_min?: number; max_chunk_min?: number } | undefined;
  const granularity = blockRules?.slot_granularity_min ?? 15;

  const today = todayKey(timeZone);
  const from = useMemo(() => {
    const base = startOfWeek(today, weekStartsOn, timeZone);
    return addDays(base, offsetWeeks * 7);
  }, [today, weekStartsOn, timeZone, offsetWeeks]);
  const week = useWeek(from, { proposals: overlayOn });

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

  /** Where a drag would land: target day + snapped start/end + protected-overlap verdict. */
  const dragTarget = (event: DragEndEvent | DragOverEvent) => {
    const data = event.active.data.current as DragData | undefined;
    const over = event.over;
    const initial = event.active.rect.current.initial;
    if (!data || !over || !initial) return null;
    const date = String(over.data.current?.["date"] ?? "");
    const day = week.data?.days.find((d) => d.date === date);
    if (!day) return null;
    // Where the block would sit: its start position plus the drag delta. Using
    // `rect.current.translated` here read back the *unmoved* rect while the
    // pointer stayed inside the same day column (dnd-kit only refreshes it once
    // the active node's collision target changes), so a vertical drag inside a
    // day snapped straight back to its old time while a cross-day drag worked.
    const rawMinutes = range.start + (initial.top + event.delta.y - over.rect.top) / PX_PER_MIN;
    const startMinutes = Math.max(
      range.start,
      Math.min(range.end, snapToGrid(rawMinutes, granularity)),
    );
    const duration =
      data.type === "block"
        ? data.block.minutes
        : data.type === "ghost"
          ? Math.max(
              15,
              (new Date(
                ghostInterval(data.proposal)?.end ?? data.proposal.to_interval?.["end"] ?? 0,
              ).getTime() -
                new Date(
                  ghostInterval(data.proposal)?.start ?? data.proposal.to_interval?.["start"] ?? 0,
                ).getTime()) /
                60_000,
            )
          : data.minutes;
    const startIso = zonedIsoAt(date, startMinutes, timeZone);
    const endIso = zonedIsoAt(date, startMinutes + duration, timeZone);
    const invalid = overlapsProtected(
      day.blocks,
      new Date(startIso).getTime(),
      new Date(endIso).getTime(),
      data.type === "block" ? data.block.id : undefined,
    );
    return { data, date, startIso, endIso, invalid };
  };

  const onDragOver = (event: DragOverEvent) => {
    const target = dragTarget(event);
    setOverDay(target?.date ?? null);
    setOverInvalid(target?.invalid ?? false);
    setDragGuide(
      target
        ? {
            date: target.date,
            startMin: minutesOfDay(target.startIso, timeZone),
            endMin: minutesOfDay(target.endIso, timeZone),
            startIso: target.startIso,
          }
        : null,
    );
  };

  const onDragEnd = (event: DragEndEvent) => {
    setOverDay(null);
    setOverInvalid(false);
    setDragGuide(null);
    const target = dragTarget(event);
    if (!target) return;
    if (target.invalid) {
      setDragError("Can't drop there — that slot holds a prayer or qada.");
      return;
    }
    setDragError(null);
    if (target.data.type === "block") {
      setMoveError(null);
      move.mutate(
        {
          placementId: target.data.block.id,
          start: target.startIso,
          end: target.endIso,
        },
        {
          onError: (e) =>
            setMoveError(e instanceof Error ? e.message : "The block could not be moved."),
        },
      );
    } else if (target.data.type === "ghost") {
      const { proposal } = target.data;
      setOverrides((prev) => ({
        ...prev,
        [proposal.change_id]: { start: target.startIso, end: target.endIso },
      }));
      setOverrideNote(`${proposal.title} will be pinned at the new time when you apply.`);
      setReviewOpen(true);
    } else {
      createPlacement.mutate({
        taskId: target.data.taskId,
        start: target.startIso,
        end: target.endIso,
      });
    }
  };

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
  const nowMin = minutesOfDay(nowAt.toISOString(), timeZone);
  const nowInWeek =
    week.data.days.some((d) => d.date === today) && nowMin >= range.start && nowMin <= range.end;
  const hourMarks = [];
  for (let m = Math.ceil(range.start / 60) * 60; m <= range.end; m += 60) hourMarks.push(m);

  return (
    <div className="flex w-full flex-col gap-3 pb-4">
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
          <ShellHeaderSubtitle>
            {fmtDay(from, timeZone)} · {formatDuration(week.data.total_planned_min)} planned
          </ShellHeaderSubtitle>
          <ProposalToggle on={overlayOn} onToggle={toggleOverlay} />
          {proposedRun ? (
            <button
              type="button"
              onClick={() => setReviewOpen(true)}
              className="rounded-full bg-primary px-2 py-1 text-label-lg font-medium text-on-primary"
            >
              Review {proposedRun.changes.length} change
              {proposedRun.changes.length === 1 ? "" : "s"}
            </button>
          ) : null}
        </div>
      </div>

      <DndContext
        sensors={sensors}
        onDragOver={onDragOver}
        onDragEnd={onDragEnd}
        onDragCancel={() => {
          setOverDay(null);
          setOverInvalid(false);
          setDragGuide(null);
        }}
      >
        {dragError || moveError ? (
          <p
            role="alert"
            className="rounded-card border border-danger/40 bg-danger/10 px-3 py-2 text-body-sm text-danger"
          >
            {dragError ?? moveError}
          </p>
        ) : null}
        {overrideNote ? (
          <p
            role="status"
            className="rounded-card border border-warning/40 bg-warning/10 px-3 py-2 text-body-sm text-ink"
          >
            {overrideNote}
          </p>
        ) : null}
        {reviewOpen && proposedRun && shellMode === "mobile" ? (
          <Sheet open={reviewOpen} onOpenChange={setReviewOpen} side="bottom" title="Plan review">
            <ReviewPanel
              run={proposedRun}
              timeZone={timeZone}
              overrides={overrides}
              onClose={() => setReviewOpen(false)}
              onApplied={() => setOverrides({})}
            />
          </Sheet>
        ) : null}
        <div className="md:hidden">
          <WeekAgenda
            days={week.data.days}
            today={today}
            timeZone={timeZone}
            proposals={overlayOn ? week.data.proposals : []}
            onProposalOpen={() => setReviewOpen(true)}
            onOpen={setSelected}
            onSwipe={(block) => {
              if (block.kind === "habit")
                skipHabit.mutate({ habitId: block.ref_id, scope: "today" });
              else defer.mutate({ taskId: block.ref_id, until: addDays(today, 1) });
            }}
          />
        </div>
        <div className="hidden min-w-0 items-start gap-3 md:flex">
          <details className="sticky top-2 w-44 shrink-0 self-start" open>
            <SurfacePanel radius={18} outerClassName="max-h-[calc(100dvh-8rem)]">
              <div className="min-h-0 overflow-y-auto p-2">
                <summary className="cursor-pointer text-label-sm font-semibold tracking-[0.6px] text-muted uppercase">
                  Unscheduled ({trayTasks.data?.items.length ?? 0})
                </summary>
                <ul className="mt-1 flex flex-col gap-1">
                  {(trayTasks.data?.items ?? []).map((task) => (
                    <TrayItem
                      key={task.id}
                      taskId={task.id}
                      title={task.title}
                      minutes={Math.min(
                        task.remaining_min ?? task.est_min ?? 60,
                        blockRules?.max_chunk_min ?? task.remaining_min ?? task.est_min ?? 60,
                      )}
                    />
                  ))}
                  {trayTasks.isLoading ? (
                    <li className="text-label-sm text-muted">Loading…</li>
                  ) : null}
                </ul>
              </div>
            </SurfacePanel>
          </details>

          <div className="min-w-0 flex-1">
            <SurfacePanel radius={22}>
              <div className="min-w-0 overflow-x-auto p-3">
                {week.data.days.every((d) => d.blocks.length === 0) ? (
                  <EmptyState
                    title="Nothing planned this week"
                    body="The grid is empty. Capture a task or drag one from the unscheduled tray once dragging lands."
                  />
                ) : (
                  <div className="min-w-[760px]">
                    <div className="flex gap-1">
                      <div aria-hidden className="w-10 shrink-0" />
                      {week.data.days.map((day) => {
                        const overloadValues = day.overload ? Object.values(day.overload) : [];
                        const shortMin = overloadValues.length
                          ? Math.max(...overloadValues.map(Number))
                          : 0;
                        return (
                          <div key={day.date} className="min-w-0 flex-1">
                            <DayChip
                              day={day}
                              shortMin={shortMin}
                              today={today}
                              timeZone={timeZone}
                            />
                          </div>
                        );
                      })}
                    </div>
                    <div className="relative flex gap-1">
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
                        return (
                          <section
                            key={day.date}
                            aria-label={fmtDay(day.date, timeZone)}
                            className="min-w-0 flex-1"
                          >
                            <DayColumn
                              date={day.date}
                              office={office}
                              rangeStart={range.start}
                              rangeEnd={range.end}
                              invalid={overDay === day.date && overInvalid}
                              highlighted={overDay === day.date && !overInvalid}
                              granularity={granularity}
                              guide={
                                dragGuide && dragGuide.date === day.date
                                  ? {
                                      startMin: dragGuide.startMin,
                                      endMin: dragGuide.endMin,
                                      label: formatTime(dragGuide.startIso, timeZone),
                                      invalid: overInvalid,
                                    }
                                  : null
                              }
                              formatMinute={(minutes) =>
                                formatTime(zonedIsoAt(day.date, minutes, timeZone), timeZone)
                              }
                              onPick={(startMin, endMin) => {
                                const start = zonedIsoAt(day.date, startMin, timeZone);
                                const end = zonedIsoAt(day.date, endMin, timeZone);
                                window.dispatchEvent(
                                  new CustomEvent("tartib:capture", { detail: { start, end } }),
                                );
                              }}
                            >
                              {(() => {
                                // Blocks *and* proposal ghosts share the column in
                                // lanes: a ghost drawn over a real block hides it.
                                const ghostLayers: {
                                  key: string;
                                  proposal: (typeof week.data.proposals)[number];
                                  interval: { start: string; end: string };
                                  faded: boolean;
                                }[] = [];
                                if (overlayOn) {
                                  for (const proposal of week.data.proposals) {
                                    const original = originalInterval(proposal);
                                    if (original && dayKey(original.start, timeZone) === day.date)
                                      ghostLayers.push({
                                        key: `${proposal.change_id}-from`,
                                        proposal,
                                        interval: original,
                                        faded: true,
                                      });
                                    const proposed = ghostInterval(proposal);
                                    // A ghost dropped somewhere else stores an override:
                                    // draw it at the picked time so the drag visibly lands
                                    // ("will be pinned") instead of snapping back.
                                    const override = overrides[proposal.change_id];
                                    const ghost = override
                                      ? { start: override.start, end: override.end }
                                      : proposed;
                                    if (ghost && dayKey(ghost.start, timeZone) === day.date)
                                      ghostLayers.push({
                                        key: `${proposal.change_id}-to`,
                                        proposal,
                                        interval: ghost,
                                        faded: false,
                                      });
                                  }
                                }
                                const lanes = assignLanes([
                                  ...day.blocks.map((b) => ({
                                    start: new Date(b.start).getTime(),
                                    end: new Date(b.end).getTime(),
                                  })),
                                  ...ghostLayers.map((layer) => ({
                                    start: new Date(layer.interval.start).getTime(),
                                    end: new Date(layer.interval.end).getTime(),
                                  })),
                                ]);
                                const ghostLane = (index: number) =>
                                  lanes[day.blocks.length + index] ?? { lane: 0, lanes: 1 };

                                return (
                                  <>
                                    {day.blocks.map((block, blockIndex) => {
                                      const top =
                                        (Math.max(
                                          range.start,
                                          minutesOfDay(block.start, timeZone),
                                        ) -
                                          range.start) *
                                        PX_PER_MIN;
                                      const height = Math.max(
                                        block.kind === "prayer" || block.kind === "qada" ? 24 : 26,
                                        (minutesOfDay(block.end, timeZone) -
                                          minutesOfDay(block.start, timeZone)) *
                                          PX_PER_MIN,
                                      );
                                      return (
                                        <DraggableBlock
                                          key={block.id}
                                          block={block}
                                          timeZone={timeZone}
                                          top={top}
                                          height={height}
                                          lane={lanes[blockIndex]}
                                          onOpen={setSelected}
                                          onPinHere={() =>
                                            move.mutate({
                                              placementId: block.id,
                                              start: block.start,
                                              end: block.end,
                                            })
                                          }
                                          onUnpin={() => unpin.mutate({ placementId: block.id })}
                                          onDone={() => {
                                            if (block.kind === "habit")
                                              logHabit.mutate({
                                                habitId: block.ref_id,
                                                done: true,
                                              });
                                            else
                                              logProgress.mutate({
                                                taskId: block.ref_id,
                                                done: true,
                                              });
                                          }}
                                          onSecondary={() => {
                                            if (block.kind === "habit")
                                              skipHabit.mutate({
                                                habitId: block.ref_id,
                                                scope: "today",
                                              });
                                            else
                                              defer.mutate({
                                                taskId: block.ref_id,
                                                until: addDays(today, 1),
                                              });
                                          }}
                                          onResize={(deltaMin) => {
                                            const end = new Date(
                                              new Date(block.end).getTime() + deltaMin * 60_000,
                                            );
                                            move.mutate({
                                              placementId: block.id,
                                              start: block.start,
                                              end: end.toISOString(),
                                            });
                                          }}
                                        />
                                      );
                                    })}
                                    {ghostLayers.map((layer, layerIndex) => {
                                      const { key, proposal, interval, faded } = layer;
                                      const top =
                                        (Math.max(
                                          range.start,
                                          minutesOfDay(interval.start, timeZone),
                                        ) -
                                          range.start) *
                                        PX_PER_MIN;
                                      const height = Math.max(
                                        26,
                                        (minutesOfDay(interval.end, timeZone) -
                                          minutesOfDay(interval.start, timeZone)) *
                                          PX_PER_MIN,
                                      );
                                      const lane = ghostLane(layerIndex);
                                      return faded ? (
                                        <div
                                          key={key}
                                          className="absolute z-20"
                                          style={{ top, height, ...laneStyle(lane, 2) }}
                                        >
                                          <ProposalGhost
                                            proposal={proposal}
                                            timeZone={timeZone}
                                            faded
                                            dense={height < 36}
                                          />
                                        </div>
                                      ) : (
                                        <GhostDraggable
                                          key={key}
                                          proposal={proposal}
                                          timeZone={timeZone}
                                          top={top}
                                          height={height}
                                          lane={lane}
                                        />
                                      );
                                    })}
                                  </>
                                );
                              })()}
                            </DayColumn>
                          </section>
                        );
                      })}
                      {nowInWeek ? (
                        <div
                          aria-hidden
                          data-testid="now-line"
                          className="pointer-events-none absolute right-0 left-10 z-30"
                          style={{ top: (nowMin - range.start) * PX_PER_MIN }}
                        >
                          <div className="h-px w-full bg-danger" />
                          <span className="absolute -top-2 -left-1 flex size-2 rounded-full bg-danger" />
                        </div>
                      ) : null}
                    </div>
                  </div>
                )}
              </div>
            </SurfacePanel>
          </div>
        </div>
      </DndContext>

      {reviewOpen && proposedRun && shellMode !== "mobile" ? (
        <ShellAside label="Plan review">
          <SurfacePanel
            radius={22}
            outerClassName="min-h-0 flex-1"
            className="min-h-0 flex-1 min-w-0"
          >
            <ReviewPanel
              run={proposedRun}
              timeZone={timeZone}
              overrides={overrides}
              onClose={() => setReviewOpen(false)}
              onApplied={() => setOverrides({})}
            />
          </SurfacePanel>
        </ShellAside>
      ) : null}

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

/** One day's header chip (date, done-total, flagged line) — a row of its own
 *  above the columns so the hour gutter starts level with the timeline, not
 *  with the chips. */
function DayChip({
  day,
  shortMin,
  today,
  timeZone,
}: {
  day: { date: string; done_min: number; deadlines?: number | null };
  shortMin: number;
  today: string;
  timeZone: string;
}) {
  return (
    <div className="mb-1">
      <Surface
        radius={18}
        className={cn("p-px", day.date === today ? "bg-primary/50" : "bg-hairline")}
      >
        <Surface radius={17} className="bg-surface-2 px-2.5 py-2">
          <p
            className={cn(
              "flex items-center gap-1.5 truncate text-body-sm font-semibold",
              day.date === today ? "text-primary" : "text-ink",
            )}
          >
            {fmtDay(day.date, timeZone)}
            {day.date === today ? (
              <span aria-hidden className="size-1.5 rounded-full bg-primary" />
            ) : null}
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
        </Surface>
      </Surface>
    </div>
  );
}

function DayColumn({
  date,
  office,
  rangeStart,
  rangeEnd,
  invalid,
  highlighted,
  granularity,
  guide,
  formatMinute,
  onPick,
  children,
}: {
  date: string;
  office?: { start?: string; end?: string } | null;
  rangeStart: number;
  rangeEnd: number;
  invalid: boolean;
  highlighted: boolean;
  /** Snap step for a picked range, in minutes. */
  granularity: number;
  /** Drop guide while another block is being dragged over this day. */
  guide?: { startMin: number; endMin: number; label: string; invalid: boolean } | null;
  formatMinute?: (minutes: number) => string;
  /** Click or drag on empty space: the range chosen, in minutes since midnight. */
  onPick?: (startMin: number, endMin: number) => void;
  children: React.ReactNode;
}) {
  const { setNodeRef, isOver } = useDroppable({ id: `day:${date}`, data: { date } });
  const [pick, setPick] = useState<{ anchor: number; to: number } | null>(null);
  const snap = (minutes: number) =>
    Math.max(
      rangeStart,
      Math.min(rangeEnd - granularity, Math.round(minutes / granularity) * granularity),
    );
  const minutesAt = (clientY: number, el: HTMLElement) => {
    const rect = el.getBoundingClientRect();
    return snap(rangeStart + (clientY - rect.top) / PX_PER_MIN);
  };
  const pickRange = pick
    ? {
        from: Math.min(pick.anchor, pick.to),
        to: Math.max(pick.anchor, pick.to) + granularity,
      }
    : null;

  return (
    <div
      ref={setNodeRef}
      data-day={date}
      data-invalid={invalid || undefined}
      className={cn(
        "relative border-r border-hairline",
        isOver && invalid && "bg-danger/10",
        isOver && highlighted && "bg-primary/5 ring-2 ring-primary/40 ring-inset",
      )}
      style={{
        height: (rangeEnd - rangeStart) * PX_PER_MIN,
        // One faint rule per hour, the Notion-calendar grid. Offset so a
        // range that starts mid-hour still lines its rules up with the labels.
        backgroundImage: "linear-gradient(to bottom, var(--hairline) 1px, transparent 1px)",
        backgroundSize: `100% ${60 * PX_PER_MIN}px`,
        backgroundPositionY: `${(Math.ceil(rangeStart / 60) * 60 - rangeStart) * PX_PER_MIN}px`,
      }}
      onPointerDown={(event) => {
        if (!onPick || event.button !== 0) return;
        const target = event.target as HTMLElement;
        // Blocks, ghosts, menus and buttons own their own pointer gestures.
        if (target.closest("[data-testid=block-card],[data-testid=proposal-ghost],button")) return;
        const anchor = minutesAt(event.clientY, event.currentTarget);
        event.currentTarget.setPointerCapture?.(event.pointerId);
        setPick({ anchor, to: anchor });
      }}
      onPointerMove={(event) => {
        if (!pick) return;
        setPick({ anchor: pick.anchor, to: minutesAt(event.clientY, event.currentTarget) });
      }}
      onPointerUp={(event) => {
        if (!pick) return;
        const end = Math.max(pick.anchor, minutesAt(event.clientY, event.currentTarget));
        setPick(null);
        onPick?.(pick.anchor, end + granularity);
      }}
      onPointerCancel={() => setPick(null)}
    >
      {office?.start && office?.end ? (
        <div
          aria-hidden
          className="absolute inset-x-0 bg-surface-2/70"
          style={{
            top: (timeToMinutes(office.start, rangeStart) - rangeStart) * PX_PER_MIN,
            height: Math.max(
              0,
              (timeToMinutes(office.end, rangeEnd) - timeToMinutes(office.start, rangeStart)) *
                PX_PER_MIN,
            ),
          }}
        />
      ) : null}
      {pickRange ? (
        <div
          aria-hidden
          data-testid="slot-pick"
          className="pointer-events-none absolute inset-x-0.5 z-40 rounded-card border-2 border-primary bg-primary/20"
          style={{
            top: (pickRange.from - rangeStart) * PX_PER_MIN,
            height: (pickRange.to - pickRange.from) * PX_PER_MIN,
          }}
        >
          <span className="absolute -top-2.5 left-1 rounded-full bg-primary px-1.5 text-label-sm font-semibold text-on-primary tabular-nums">
            {formatMinute?.(pickRange.from) ?? ""}
          </span>
        </div>
      ) : null}
      {guide ? (
        <div
          aria-hidden
          data-testid="drop-guide"
          className="pointer-events-none absolute inset-x-0 z-40"
          style={{
            top: (guide.startMin - rangeStart) * PX_PER_MIN,
            height: Math.max(2, (guide.endMin - guide.startMin) * PX_PER_MIN),
          }}
        >
          <div
            className={cn(
              "h-full rounded-card border-2",
              guide.invalid ? "border-danger/70 bg-danger/10" : "border-primary/70 bg-primary/10",
            )}
          />
          <span
            className={cn(
              "absolute -top-2.5 left-1 rounded-full px-1.5 text-label-sm font-semibold tabular-nums",
              guide.invalid ? "bg-danger text-on-primary" : "bg-primary text-on-primary",
            )}
          >
            {guide.label}
          </span>
        </div>
      ) : null}
      {children}
    </div>
  );
}

const DRAGGABLE_KINDS = new Set(["task_chunk", "habit", "pinned"]);

function DraggableBlock({
  block,
  timeZone,
  top,
  height,
  lane,
  onOpen,
  onPinHere,
  onUnpin,
  onDone,
  onSecondary,
  onResize,
}: {
  block: Block;
  timeZone: string;
  top: number;
  height: number;
  /** Side-by-side lane when blocks overlap (see lib/lanes). */
  lane?: LaneSlot;
  onOpen: (block: Block) => void;
  onPinHere: () => void;
  onUnpin: () => void;
  onDone: () => void;
  onSecondary: () => void;
  onResize: (deltaMin: number) => void;
}) {
  const draggable = DRAGGABLE_KINDS.has(block.kind);
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({
    id: block.id,
    disabled: !draggable,
    data: { type: "block", block } satisfies DragData,
  });
  const menu = (
    <Popover
      trigger={
        <button
          type="button"
          aria-label={`Actions for ${block.title}`}
          className="absolute top-1 right-1 z-20 rounded-full bg-surface-2 px-1.5 text-label-sm text-muted hover:text-ink"
          onPointerDown={(e) => e.stopPropagation()}
        >
          ⋯
        </button>
      }
    >
      <div className="flex flex-col gap-1 text-body-sm">
        <button type="button" className="text-left hover:underline" onClick={() => onOpen(block)}>
          Open
        </button>
        <button type="button" className="text-left hover:underline" onClick={onPinHere}>
          Pin here
        </button>
        {block.pinned ? (
          <button type="button" className="text-left hover:underline" onClick={onUnpin}>
            Unpin
          </button>
        ) : null}
        <button type="button" className="text-left hover:underline" onClick={onDone}>
          Mark done
        </button>
        <button type="button" className="text-left hover:underline" onClick={onSecondary}>
          {block.kind === "habit" ? "Skip today" : "Defer to tomorrow"}
        </button>
        {block.kind === "task_chunk" ? (
          <>
            <button
              type="button"
              className="text-left hover:underline"
              onClick={() => onResize(30)}
            >
              Extend 30m
            </button>
            <button
              type="button"
              className="text-left hover:underline"
              onClick={() => onResize(-30)}
            >
              Shorten 30m
            </button>
          </>
        ) : null}
      </div>
    </Popover>
  );

  const isPrayer = block.kind === "prayer" || block.kind === "qada";
  const prayerStyle = BLOCK_STYLES[block.kind === "pinned" ? "task_chunk" : block.kind];
  const PrayerIcon = prayerStyle.icon;

  return (
    <div
      ref={draggable ? setNodeRef : undefined}
      {...(draggable ? listeners : {})}
      {...(draggable ? attributes : {})}
      className={cn("absolute overflow-hidden", draggable && "touch-none", isDragging && "z-30")}
      style={{
        top,
        height,
        ...(lane ? laneStyle(lane, 2) : { left: 2, right: 2 }),
        transform: transform ? `translate3d(${transform.x}px, ${transform.y}px, 0)` : undefined,
      }}
    >
      {isPrayer ? (
        <button
          type="button"
          onClick={() => onOpen(block)}
          className="flex h-full w-full items-center justify-between gap-1.5 rounded-full px-2.5 text-label-lg font-medium"
          style={{
            background: `var(${prayerStyle.bgVar})`,
            color: `var(${prayerStyle.colorVar})`,
            border: `1px solid var(${prayerStyle.colorVar})`,
          }}
        >
          <span className="flex min-w-0 items-center gap-1.5">
            <PrayerIcon aria-hidden className="size-3.5 shrink-0" />
            <span className="truncate">{block.title}</span>
          </span>
          <span className="shrink-0 tabular-nums">{formatTime(block.start, timeZone)}</span>
        </button>
      ) : (
        <BlockCard
          block={block}
          timeZone={timeZone}
          onOpen={onOpen}
          className="h-full rounded-card"
          dense={height < 44}
          footerTime={height >= 84}
        />
      )}
      {!isPrayer ? menu : null}
    </div>
  );
}

function TrayItem({ taskId, title, minutes }: { taskId: string; title: string; minutes: number }) {
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({
    id: `tray:${taskId}`,
    data: { type: "tray", taskId, minutes } satisfies DragData,
  });
  return (
    <li
      ref={setNodeRef}
      {...listeners}
      {...attributes}
      data-testid={`tray-${taskId}`}
      className={cn(
        "touch-none rounded-card border border-hairline bg-surface-2 px-2.5 py-2 text-body-sm",
        isDragging && "opacity-60",
      )}
      style={{
        transform: transform ? `translate3d(${transform.x}px, ${transform.y}px, 0)` : undefined,
      }}
    >
      <span className="flex items-center justify-between gap-2">
        <span className="text-label-sm font-semibold text-task">Task</span>
        <span className="text-label-sm text-muted tabular-nums">
          {formatDuration(minutes, { compact: true })}
        </span>
      </span>
      <span className="mt-0.5 block truncate font-medium text-ink">{title}</span>
      <span className="block text-label-sm text-muted tabular-nums">
        {formatDuration(minutes, { compact: true })} left
      </span>
    </li>
  );
}

/**
 * Week agenda, mobile (WEB-12): grouped by day with done totals and overload
 * headers; swipe a row left for its tomorrow action (defer a task, skip a
 * habit) with the server's undo toast; a sticky overload card links to
 * Decisions while any day is flagged.
 */
export function WeekAgenda({
  days,
  today,
  timeZone,
  proposals = [],
  onOpen,
  onSwipe,
  onProposalOpen,
}: {
  days: {
    date: string;
    done_min: number;
    overload: Record<string, number> | null;
    blocks: Block[];
  }[];
  today: string;
  timeZone: string;
  proposals?: Proposal[];
  onOpen: (block: Block) => void;
  onSwipe: (block: Block) => void;
  onProposalOpen?: () => void;
}) {
  const anyOverload = days.some(
    (d) => d.overload && Object.values(d.overload).some((v) => Number(v) > 0),
  );
  return (
    <div className="flex flex-col gap-3">
      {days.map((day) => {
        const shortMin = day.overload ? Math.max(0, ...Object.values(day.overload).map(Number)) : 0;
        return (
          <section key={day.date} aria-label={fmtDay(day.date, timeZone)}>
            <h2
              className={cn(
                "text-label-sm font-semibold tracking-[0.6px] uppercase",
                shortMin > 0 ? "text-danger" : day.date === today ? "text-primary" : "text-muted",
              )}
            >
              {fmtDay(day.date, timeZone).toUpperCase()}
              {day.date === today ? " · TODAY" : ""} ·{" "}
              {formatDuration(day.done_min, { compact: true })} done
              {shortMin > 0
                ? ` · FLAGGED: ${formatDuration(shortMin, { compact: true })} SHORT`
                : ""}
            </h2>
            {day.blocks.length === 0 ? (
              <p className="mt-1 text-body-sm text-muted">Nothing planned.</p>
            ) : (
              <ol className="mt-1 flex flex-col gap-1">
                {day.blocks.map((block) => (
                  <AgendaRow
                    key={block.id}
                    block={block}
                    timeZone={timeZone}
                    onOpen={onOpen}
                    onSwipe={onSwipe}
                  />
                ))}
                {proposals
                  .filter((p) => {
                    const ghost = ghostInterval(p);
                    return ghost && dayKey(ghost.start, timeZone) === day.date;
                  })
                  .map((proposal) => (
                    <li key={proposal.change_id} className="h-14">
                      <ProposalGhost
                        proposal={proposal}
                        timeZone={timeZone}
                        onOpen={onProposalOpen ? () => onProposalOpen() : undefined}
                      />
                    </li>
                  ))}
              </ol>
            )}
          </section>
        );
      })}
      {anyOverload ? (
        <a
          href="/decisions"
          className="sticky bottom-2 flex items-center justify-between rounded-card border border-danger/40 bg-danger/10 px-3 py-2 text-body-sm text-ink"
        >
          <span>
            <strong className="font-semibold text-danger">OVERLOAD</strong>{" "}
            <span className="text-muted">— a day cannot hold its plan</span>
          </span>
          <span aria-hidden>→</span>
        </a>
      ) : null}
    </div>
  );
}

function AgendaRow({
  block,
  timeZone,
  onOpen,
  onSwipe,
}: {
  block: Block;
  timeZone: string;
  onOpen: (block: Block) => void;
  onSwipe: (block: Block) => void;
}) {
  const startX = useRef<number | null>(null);
  const swipable = block.kind === "task_chunk" || block.kind === "habit" || block.kind === "pinned";
  return (
    <li
      data-testid={`agenda-${block.id}`}
      className="rounded-card"
      onTouchStart={(e) => {
        startX.current = e.touches[0]?.clientX ?? null;
      }}
      onTouchEnd={(e) => {
        const endX = e.changedTouches[0]?.clientX ?? null;
        if (swipable && startX.current != null && endX != null && startX.current - endX > 60)
          onSwipe(block);
        startX.current = null;
      }}
    >
      <BlockCard block={block} timeZone={timeZone} onOpen={onOpen} />
      {block.kind === "habit" && block.compressed_from ? (
        <p className="text-label-sm text-warning">
          would shrink — compressed from {formatDuration(block.compressed_from, { compact: true })}
        </p>
      ) : null}
    </li>
  );
}

/**
 * A draggable ghost (WEB-20): dropping it on another slot stores an
 * override for that change — it then applies at the picked time ("will be
 * pinned") instead of the engine's. Deletes have nothing to drag.
 */
function GhostDraggable({
  proposal,
  timeZone,
  top,
  height,
  lane,
}: {
  proposal: Proposal;
  timeZone: string;
  top: number;
  height: number;
  lane?: LaneSlot;
}) {
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({
    id: `ghost:${proposal.change_id}`,
    disabled: proposal.kind === "delete",
    data: { type: "ghost", proposal } satisfies DragData,
  });
  return (
    <div
      ref={setNodeRef}
      {...listeners}
      {...attributes}
      data-testid={`ghost-${proposal.change_id}`}
      className={cn("absolute z-20 touch-none", isDragging && "z-30")}
      style={{
        top,
        height,
        ...(lane ? laneStyle(lane, 2) : { left: 2, right: 2 }),
        transform: transform ? `translate3d(${transform.x}px, ${transform.y}px, 0)` : undefined,
      }}
    >
      <ProposalGhost proposal={proposal} timeZone={timeZone} dense={height < 36} />
    </div>
  );
}
