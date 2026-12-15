"use client";

import Link from "next/link";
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
import { BlockCard, type Block } from "./components/BlockCard";
import { BlockDrawer } from "./components/BlockDrawer";
import { ProposalGhost, ProposalToggle, useProposalOverlay } from "./components/ProposalGhost";
import { Timeline } from "./components/Timeline";

/**
 * Today (WEB-10, Figma `Tartib — Today` 1:6966 desktop / 1:11629 mobile):
 * stat strip, the day timeline, and the context column — what's in progress
 * (with the one-gesture +15m/+30m/Done), habits today (tick/skip in one tap),
 * what's up next, engine notices and the flags card. Clicking any block
 * opens the BlockDrawer with its placement rationale.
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

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-4 px-4 py-4 md:px-6">
      <div className="flex items-center justify-between gap-2">
        <p className="text-body-sm text-muted">
          {fmtDay(data.date, timeZone)} · {formatDuration(data.stats.left_min)} left
          {habitsNeeding
            ? ` · ${habitsNeeding} habit${habitsNeeding === 1 ? "" : "s"} need${habitsNeeding === 1 ? "s" : ""} you`
            : ""}
        </p>
        <ProposalToggle on={overlayOn} onToggle={toggleOverlay} />
      </div>

      <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
        <Stat label="Planned" value={formatDuration(data.stats.planned_min)} />
        <Stat label="Done" value={formatDuration(data.stats.done_min)} />
        <Stat label="Left" value={formatDuration(data.stats.left_min)} />
        <Stat label="Slack" value={formatDuration(data.stats.slack_min)} />
      </div>

      {data.flags_count > 0 ? (
        <Link
          href="/decisions"
          className="flex items-center justify-between rounded-card border border-danger/40 bg-danger/10 px-4 py-3 text-body-sm text-ink"
        >
          <span>
            <strong className="font-semibold">
              FLAGGED · {data.flags_count} issue{data.flags_count === 1 ? "" : "s"}
            </strong>
            <span className="text-muted"> — something needs a decision before the plan holds.</span>
          </span>
          <span aria-hidden>→</span>
        </Link>
      ) : null}

      {data.next_prayer ? (
        <section
          aria-label="Next prayer"
          className="flex items-center justify-between rounded-card border px-4 py-3 lg:hidden"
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
              <span className="tabular-nums">{formatTime(data.next_prayer.start, timeZone)}</span>
            </p>
          </div>
          <p className="font-mono text-mono-md text-ink tabular-nums">
            in {formatDuration(data.next_prayer.countdown_min)}
          </p>
        </section>
      ) : null}

      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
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

        <div className="flex flex-col gap-4">
          {current ? (
            <Card>
              <Section title="In progress">
                <BlockCard block={current} timeZone={timeZone} onOpen={setSelected} />
                <div className="mt-2 flex flex-wrap gap-2">
                  <Button size="sm" variant="secondary" onClick={() => onProgress(current, 15)}>
                    +15m
                  </Button>
                  <Button size="sm" variant="secondary" onClick={() => onProgress(current, 30)}>
                    +30m
                  </Button>
                  {current.kind === "task_chunk" ? (
                    <Button size="sm" onClick={() => onDone(current)}>
                      Done…
                    </Button>
                  ) : null}
                </div>
              </Section>
            </Card>
          ) : null}

          <Card>
            <Section
              title={`Habits today · ${data.habits_today.filter((h) => h.state === "done").length} / ${data.habits_today.length}`}
            >
              {data.habits_today.length === 0 ? (
                <p className="text-body-sm text-muted">No habits due today.</p>
              ) : (
                <ul className="flex flex-col gap-2">
                  {data.habits_today.map((habit) => (
                    <li key={habit.habit_id} className="flex items-center justify-between gap-2">
                      <div className="min-w-0">
                        <p className="truncate text-body-sm text-ink">
                          {habit.name}{" "}
                          <span className="text-muted">
                            · <Duration minutes={habit.planned_min} compact /> · {habit.streak}d
                            streak
                          </span>
                        </p>
                        {habit.warning ? (
                          <p className="text-label-sm text-danger">{habit.warning}</p>
                        ) : null}
                      </div>
                      {habit.state === "done" ? (
                        <span className="text-label-sm font-medium text-muted">Done</span>
                      ) : habit.state === "skipped" ? (
                        <span className="text-label-sm font-medium text-muted">Skipped</span>
                      ) : (
                        <span className="flex shrink-0 gap-1">
                          <Button
                            size="sm"
                            variant="secondary"
                            onClick={() => logHabit.mutate({ habitId: habit.habit_id, done: true })}
                          >
                            Tick
                          </Button>
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() =>
                              skipHabit.mutate({ habitId: habit.habit_id, scope: "today" })
                            }
                          >
                            Skip
                          </Button>
                        </span>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </Section>
          </Card>

          {data.up_next.length ? (
            <Card>
              <Section title="Up next">
                <ul className="flex flex-col gap-1">
                  {data.up_next.map((block) => (
                    <li key={block.id}>
                      <BlockCard block={block} timeZone={timeZone} onOpen={setSelected} />
                    </li>
                  ))}
                </ul>
              </Section>
            </Card>
          ) : null}

          {data.engine_notices.length ? (
            <Card>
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
            </Card>
          ) : null}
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
