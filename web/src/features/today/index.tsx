"use client";

import Link from "next/link";
import { Check, Flag, Minus } from "lucide-react";
import { useEffect, useState } from "react";
import {
  Button,
  Card,
  Duration,
  EmptyState,
  ErrorState,
  Section,
  Skeleton,
  Stat,
  formatDuration,
  formatTime,
} from "@/design/components";
import { useLogHabit, useSkipHabit } from "@/api/hooks/useHabitActions";
import { usePlacementProgress } from "@/api/hooks/usePlacementActions";
import { useToday } from "@/api/hooks/useSchedule";
import { useLogProgress } from "@/api/hooks/useTaskActions";
import { useTimezone } from "@/api/hooks/useMe";
import { fmtDay } from "@/lib/time";
import { cn } from "@/lib/cn";
import { BLOCK_STYLES, type BlockKind } from "@/design/blockStyles";
import { BlockCard, type Block } from "./components/BlockCard";
import { BlockDrawer } from "./components/BlockDrawer";
import { ProposalGhost, ProposalToggle, useProposalOverlay } from "./components/ProposalGhost";
import { Timeline } from "./components/Timeline";

type RailTab = "now" | "next" | "habits";

/**
 * Today (WEB-10, Figma `Tartib — Today` 1:6966 desktop / 1:11629 mobile):
 * the centre column carries the stat tiles and the day-timeline card; the
 * right rail (320px in the frame) carries the flagged notice card and the
 * Now / Next / Habits context card — in progress with the one-gesture
 * +15m/+30m/Done, habits today (tick/skip in one tap), what's up next and
 * engine notices. Clicking any block opens the BlockDrawer.
 */
export function TodayScreen() {
  const timeZone = useTimezone();
  const [overlayOn, toggleOverlay] = useProposalOverlay();
  const today = useToday({ proposals: overlayOn });
  const logHabit = useLogHabit();
  const skipHabit = useSkipHabit();
  const progress = usePlacementProgress();
  const logProgress = useLogProgress();
  const [selected, setSelected] = useState<Block | null>(null);
  const [now, setNow] = useState(() => new Date());
  const [railTab, setRailTab] = useState<RailTab>("now");

  const jumpToRailSection = (tab: RailTab) => {
    setRailTab(tab);
    const target =
      tab === "next"
        ? "today-rail-next"
        : tab === "habits"
          ? "today-rail-habits"
          : "today-rail-now";
    document.getElementById(target)?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  // The now-line ticks locally each minute; nothing here owns a timer of its own.
  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 60_000);
    return () => window.clearInterval(id);
  }, []);

  if (today.isLoading) return <Skeleton lines={6} className="p-4" />;
  if (today.isError || !today.data) {
    return (
      <ErrorState
        title="Today didn't load"
        message="The day view couldn't be read from the API. Your plan is untouched — this is only the read failing."
        onRetry={() => void today.refetch()}
      />
    );
  }

  const data = today.data;
  const habitsNeeding = data.habits_today.filter((h) => h.warning).length;
  const current = data.current_block;

  const onProgress = (block: Block, minutes: 15 | 30) =>
    progress.mutate({ placementId: block.id, minutes });
  const onDone = (block: Block) => logProgress.mutate({ taskId: block.ref_id, done: true });

  const currentStart = current ? new Date(current.start).getTime() : 0;
  const currentEnd = current ? new Date(current.end).getTime() : 1;
  const currentPct = current
    ? Math.min(
        100,
        Math.max(0, ((now.getTime() - currentStart) / (currentEnd - currentStart)) * 100),
      )
    : 0;
  const currentLeftMin = current
    ? Math.max(0, Math.ceil((currentEnd - now.getTime()) / 60_000))
    : 0;

  return (
    <div className="flex w-full flex-col gap-4 p-4">
      <div className="flex items-center justify-between gap-2">
        <p className="text-body-sm text-muted">
          {fmtDay(data.date, timeZone)} · {formatDuration(data.stats.left_min)} left
          {habitsNeeding
            ? ` · ${habitsNeeding} habit${habitsNeeding === 1 ? "" : "s"} need${habitsNeeding === 1 ? "s" : ""} you`
            : ""}
        </p>
        <ProposalToggle on={overlayOn} onToggle={toggleOverlay} />
      </div>

      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
        <div className="flex min-w-0 flex-col gap-4">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Planned" value={formatDuration(data.stats.planned_min)} />
            <Stat
              label="Done"
              value={formatDuration(data.stats.done_min)}
              valueClassName="text-habit"
            />
            <Stat label="Left" value={formatDuration(data.stats.left_min)} />
            <Stat
              label="Slack"
              value={formatDuration(data.stats.slack_min)}
              valueClassName="text-primary"
            />
          </div>

          {data.next_prayer ? (
            <section
              aria-label="Next prayer"
              className="flex items-center justify-between rounded-panel border px-4 py-3 shadow-card lg:hidden"
              style={{ background: "var(--prayer-bg)", borderColor: "var(--prayer)" }}
            >
              <div>
                <p
                  className="text-label-sm font-semibold tracking-[0.6px] uppercase"
                  style={{ color: "var(--prayer)" }}
                >
                  Next prayer
                </p>
                <p className="text-title-sm text-ink">
                  {data.next_prayer.name} ·{" "}
                  <span className="tabular-nums">
                    {formatTime(data.next_prayer.start, timeZone)}
                  </span>
                </p>
              </div>
              <p className="font-mono text-mono-md text-ink tabular-nums">
                in {formatDuration(data.next_prayer.countdown_min)}
              </p>
            </section>
          ) : null}

          <Card className="p-5">
            <section aria-label="Today's timeline" className="min-w-0">
              {data.timeline.length === 0 ? (
                <EmptyState
                  title="Nothing planned yet"
                  body="Today is empty. Add a task and run the plan, or import from your calendar during onboarding."
                  action={
                    <div className="flex gap-2">
                      <Link
                        href="/tasks"
                        className="inline-flex h-8 items-center justify-center rounded-control bg-primary px-3 text-label-lg font-semibold text-on-primary hover:opacity-90"
                      >
                        Add a task
                      </Link>
                      <Link
                        href="/habits"
                        className="inline-flex h-8 items-center justify-center rounded-control border border-hairline bg-surface-2 px-3 text-label-lg font-semibold text-ink hover:bg-surface-3"
                      >
                        Import from calendar
                      </Link>
                    </div>
                  }
                />
              ) : (
                <>
                  <div className="hidden lg:block">
                    <Timeline
                      blocks={data.timeline}
                      timeZone={timeZone}
                      now={now}
                      onOpen={setSelected}
                      proposals={overlayOn ? data.proposals : []}
                    />
                  </div>
                  <ol className="flex flex-col gap-1 lg:hidden" aria-label="Today's blocks">
                    {data.timeline.map((block) => (
                      <li key={block.id}>
                        <BlockCard
                          block={block}
                          timeZone={timeZone}
                          onOpen={setSelected}
                          className="rounded-md"
                        />
                      </li>
                    ))}
                    {overlayOn
                      ? data.proposals.map((proposal) => (
                          <li key={proposal.change_id} className="h-14">
                            <ProposalGhost proposal={proposal} timeZone={timeZone} />
                          </li>
                        ))
                      : null}
                  </ol>
                </>
              )}
            </section>
          </Card>
        </div>

        <div className="flex min-w-0 flex-col gap-4">
          {data.flags_count > 0 ? (
            <section
              aria-label="Flagged issues"
              className="rounded-panel border border-danger/60 bg-danger/15 p-5 shadow-card"
            >
              <p className="flex items-center justify-between text-label-sm font-semibold tracking-[0.6px] text-danger uppercase">
                <span className="flex items-center gap-1.5">
                  <Flag aria-hidden className="size-3.5" />
                  Flagged · {data.flags_count} issue{data.flags_count === 1 ? "" : "s"}
                </span>
              </p>
              <p className="mt-2 text-body-sm text-ink">
                Something needs a decision before the plan holds.
              </p>
              <Link
                href="/decisions"
                className="mt-3 inline-flex h-8 items-center rounded-full bg-danger px-3.5 text-label-lg font-semibold text-white hover:opacity-90"
              >
                Review flagged
              </Link>
            </section>
          ) : null}

          <Card className="p-4">
            <div
              role="tablist"
              aria-label="Today context"
              className="mb-4 flex items-center gap-0.5 rounded-full bg-surface-2 p-1"
            >
              {(
                [
                  ["now", "Now"],
                  ["next", "Next"],
                  ["habits", "Habits"],
                ] as const
              ).map(([tab, label]) => (
                <button
                  key={tab}
                  type="button"
                  role="tab"
                  aria-selected={railTab === tab}
                  onClick={() => jumpToRailSection(tab)}
                  className={cn(
                    "flex-1 rounded-full px-3 py-1.5 text-label-lg font-medium transition-colors",
                    railTab === tab ? "bg-surface-3 text-ink" : "text-muted hover:text-ink",
                  )}
                >
                  {label}
                </button>
              ))}
            </div>

            <div className="flex flex-col gap-5">
              {current ? (
                <div id="today-rail-now" className="scroll-mt-4">
                  <Section
                    title="In progress"
                    action={
                      <span className="text-label-sm font-medium text-primary tabular-nums">
                        {formatDuration(currentLeftMin, { compact: true })} left
                      </span>
                    }
                  >
                    <div className="rounded-card border border-hairline bg-surface-2 p-3">
                      <BlockCard block={current} timeZone={timeZone} onOpen={setSelected} />
                      <div
                        aria-hidden
                        className="mt-2 h-1 overflow-hidden rounded-full bg-surface-3"
                      >
                        <div
                          className="h-full rounded-full bg-primary"
                          style={{ width: `${currentPct}%` }}
                        />
                      </div>
                      <div className="mt-2 flex flex-wrap gap-2">
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={() => onProgress(current, 15)}
                        >
                          +15m
                        </Button>
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={() => onProgress(current, 30)}
                        >
                          +30m
                        </Button>
                        {current.kind === "task_chunk" ? (
                          <Button size="sm" onClick={() => onDone(current)}>
                            Done…
                          </Button>
                        ) : null}
                      </div>
                    </div>
                  </Section>
                </div>
              ) : null}

              <div id="today-rail-habits" className="scroll-mt-4">
                <Section
                  title={`Habits today · ${data.habits_today.filter((h) => h.state === "done").length} / ${data.habits_today.length}`}
                >
                  {data.habits_today.length === 0 ? (
                    <p className="text-body-sm text-muted">No habits due today.</p>
                  ) : (
                    <ul className="flex flex-col gap-2">
                      {data.habits_today.map((habit) => (
                        <li
                          key={habit.habit_id}
                          className="flex items-center gap-2.5 rounded-card border border-hairline bg-surface-2 px-3 py-2"
                        >
                          {habit.state === "done" ? (
                            <span
                              aria-label="Done"
                              className="flex size-7 shrink-0 items-center justify-center rounded-full bg-[var(--habit)] text-black"
                            >
                              <Check aria-hidden className="size-4" />
                            </span>
                          ) : habit.state === "skipped" ? (
                            <span
                              aria-label="Skipped"
                              className="flex size-7 shrink-0 items-center justify-center rounded-full border-2 border-hairline-strong text-muted"
                            >
                              <Minus aria-hidden className="size-4" />
                            </span>
                          ) : (
                            <button
                              type="button"
                              aria-label={`Tick ${habit.name}`}
                              onClick={() =>
                                logHabit.mutate({ habitId: habit.habit_id, done: true })
                              }
                              className="size-7 shrink-0 rounded-full border-2 border-hairline-strong transition-colors hover:border-[var(--habit)]"
                            />
                          )}
                          <div className="min-w-0 flex-1">
                            <p className="truncate text-body-sm font-medium text-ink">
                              {habit.name}
                            </p>
                            <p className="truncate text-label-sm text-muted tabular-nums">
                              <Duration minutes={habit.planned_min} compact /> · {habit.streak}d
                              streak
                            </p>
                            {habit.warning ? (
                              <p className="truncate text-label-sm text-danger">{habit.warning}</p>
                            ) : null}
                          </div>
                          {habit.state === "pending" ? (
                            <Button
                              size="sm"
                              variant="ghost"
                              className="shrink-0"
                              onClick={() =>
                                skipHabit.mutate({ habitId: habit.habit_id, scope: "today" })
                              }
                            >
                              Skip
                            </Button>
                          ) : null}
                        </li>
                      ))}
                    </ul>
                  )}
                </Section>
              </div>

              {data.up_next.length ? (
                <div id="today-rail-next" className="scroll-mt-4">
                  <Section title="Up next">
                    <ul className="flex flex-col gap-1">
                      {data.up_next.map((block) => {
                        const kind: BlockKind = block.kind === "pinned" ? "task_chunk" : block.kind;
                        const style = BLOCK_STYLES[kind];
                        const Icon = style.icon;
                        return (
                          <li key={block.id}>
                            <button
                              type="button"
                              onClick={() => setSelected(block)}
                              className="flex w-full items-center gap-2 rounded-control bg-surface-2 px-3 py-2 text-left transition-colors hover:bg-surface-3"
                            >
                              <Icon
                                aria-hidden
                                className="size-3.5 shrink-0"
                                style={{ color: `var(${style.colorVar})` }}
                              />
                              <span className="min-w-0 flex-1 truncate text-body-sm text-ink">
                                {block.title}
                              </span>
                              <span className="shrink-0 text-label-sm text-muted tabular-nums">
                                {formatTime(block.start, timeZone)}
                              </span>
                            </button>
                          </li>
                        );
                      })}
                    </ul>
                  </Section>
                </div>
              ) : null}

              {data.engine_notices.length ? (
                <Section title="Engine notices">
                  <ul className="flex flex-col gap-2">
                    {data.engine_notices.map((notice, i) => (
                      <li key={`${notice.ts}-${i}`} className="text-body-sm">
                        <span className="font-medium text-ink">{notice.title}</span>{" "}
                        <span className="text-muted">{notice.detail}</span>
                      </li>
                    ))}
                  </ul>
                </Section>
              ) : null}
            </div>
          </Card>
        </div>
      </div>

      <BlockDrawer
        block={selected}
        timeZone={timeZone}
        open={selected !== null}
        onClose={() => setSelected(null)}
        onProgress={onProgress}
        onDone={onDone}
      />
    </div>
  );
}
