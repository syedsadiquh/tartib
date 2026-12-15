"use client";

import { useState } from "react";
import {
  Button,
  Card,
  ConfirmDialog,
  EmptyState,
  ErrorState,
  LongPress,
  Section,
  Skeleton,
  StreakDots,
  formatDuration,
  type StreakDay,
} from "@/design/components";
import { useDeleteHabit, useLogHabit, useSkipHabit } from "@/api/hooks/useHabitActions";
import { useHabits } from "@/api/hooks/useHabits";
import { useSettings, useTimezone } from "@/api/hooks/useMe";
import { dayKey } from "@/lib/time";
import { cn } from "@/lib/cn";
import type { components } from "@/api/schema";
import { HabitEditor } from "./HabitEditor";
import { ReactivateSheet, SkipUntilSheet } from "./skipFlows";

export type Habit = components["schemas"]["HabitOut"];

const DAY_LETTERS = ["M", "T", "W", "T", "F", "S", "S"];

/**
 * Derives the last-7-days dots from what the DTO carries: today's occurrence
 * state is exact; earlier days are `full` while inside the current streak,
 * gaps otherwise. (A full occurrence history arrives with Insights, WEB-23.)
 */
export function streakDays(habit: Habit, timeZone: string, now: Date = new Date()): StreakDay[] {
  const days: StreakDay[] = [];
  for (let offset = 6; offset >= 0; offset--) {
    const day = new Date(now.getTime() - offset * 24 * 3_600_000);
    const key = dayKey(day, timeZone);
    if (offset === 0) {
      const state = habit.today?.occurrence_state;
      days.push({
        date: key,
        state:
          state === "done"
            ? "full"
            : state === "skipped"
              ? "skipped"
              : state === "missed"
                ? "missed"
                : "gap",
      });
    } else {
      days.push({ date: key, state: offset <= habit.streak_current ? "full" : "gap" });
    }
  }
  return days;
}

function statusLine(habit: Habit): { text: string; tone: "ok" | "warn" | "danger" } {
  if (habit.skip_warning || habit.consecutive_skips >= 2) {
    return { text: "one more ends the streak", tone: "danger" };
  }
  if (habit.consecutive_skips === 1 && !habit.skip_warning) {
    return { text: `skipped recently · streak held at ${habit.streak_current}`, tone: "ok" };
  }
  if (habit.compressions_this_week > 0) {
    return { text: `compressed ${habit.compressions_this_week}× this week`, tone: "warn" };
  }
  return { text: "no compression this week", tone: "ok" };
}

/**
 * Habits screen (WEB-17, Figma `Tartib — Habits` 1:8492 desktop / 1:12324
 * mobile): habit cards with weekday letters, streak dots and today's
 * Tick/Skip, the "under pressure" explainer, and the editor sheet.
 * Skip-until/reactivate flows are dressed up in WEB-18.
 */
export function HabitsScreen() {
  const timeZone = useTimezone();
  const habits = useHabits(["active", "ended", "archived"]);
  const settings = useSettings();
  const logHabit = useLogHabit();
  const skipHabit = useSkipHabit();
  const remove = useDeleteHabit();
  const [editor, setEditor] = useState<{ habit: Habit | null; key: string } | null>(null);
  const [toDelete, setToDelete] = useState<Habit | null>(null);
  const [skipUntilHabit, setSkipUntilHabit] = useState<Habit | null>(null);
  const [reactivateHabit, setReactivateHabit] = useState<Habit | null>(null);

  if (habits.isLoading) return <Skeleton lines={6} className="p-4" />;
  if (habits.isError || !habits.data) {
    return (
      <ErrorState
        title="Habits did not load"
        message="The habits list couldn't be read from the API. Nothing was changed — this is only the read failing."
        onRetry={() => void habits.refetch()}
      />
    );
  }

  const { active, ended, archived } = habits.data;
  const todays = active.map((h) => h.today?.occurrence_state).filter(Boolean);
  const kept = todays.filter((s) => s === "done").length;
  const pct = todays.length ? Math.round((kept / todays.length) * 100) : 0;
  const habitDefaults = ((settings.data ?? {}) as Record<string, unknown>)["habit_defaults"] as
    Record<string, unknown> | undefined;

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-4 px-4 py-4 md:px-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-body-sm text-muted">
          Habits · {active.length} active · {pct}% this week · compress under pressure, never
          displaced
        </p>
        <Button size="sm" onClick={() => setEditor({ habit: null, key: `new-${Date.now()}` })}>
          + New habit
        </Button>
      </div>

      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_300px]">
        <div className="flex flex-col gap-4">
          {active.length === 0 ? (
            <EmptyState
              title="No habits yet"
              body="Create your first habit and the engine will protect its slot under pressure."
            />
          ) : (
            <div className="grid gap-3 md:grid-cols-2">
              {active.map((habit) => {
                const status = statusLine(habit);
                const todayState = habit.today?.occurrence_state;
                return (
                  <Card key={habit.id}>
                    <LongPress onLongPress={() => setSkipUntilHabit(habit)}>
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <p className="truncate text-title-sm font-semibold text-ink">
                            {habit.name}
                          </p>
                          <p
                            className="text-label-sm tracking-[0.35em] text-muted"
                            aria-label={`Due ${habit.weekdays.join(", ")}`}
                          >
                            {DAY_LETTERS.map((letter, i) => (
                              <span
                                key={i}
                                className={
                                  habit.weekdays.includes(i + 1) ? "font-bold text-ink" : undefined
                                }
                              >
                                {letter}
                              </span>
                            ))}
                          </p>
                        </div>
                        <StreakDots
                          days={streakDays(habit, timeZone)}
                          label={`${habit.name} last 7 days`}
                        />
                      </div>
                      <p className="mt-1 text-body-sm text-muted">
                        {habit.is_hard ? (
                          <>never compressible</>
                        ) : (
                          <>
                            {formatDuration(habit.ideal_min, { compact: true })} → min{" "}
                            {formatDuration(habit.min_min, { compact: true })}
                          </>
                        )}{" "}
                        · {habit.not_before.slice(0, 5)}–{habit.not_after.slice(0, 5)}
                        {habit.ideal_time ? ` · ideal ${habit.ideal_time.slice(0, 5)}` : ""} ·{" "}
                        {habit.streak_current}d streak
                      </p>
                      <p
                        className={cn(
                          "mt-1 text-label-sm font-medium",
                          status.tone === "danger"
                            ? "text-danger"
                            : status.tone === "warn"
                              ? "text-warning"
                              : "text-muted",
                        )}
                      >
                        {status.text}
                        {habit.consecutive_skips >= 2 ? (
                          <span className="ml-1.5 rounded-full bg-danger/15 px-1.5 py-px text-label-sm font-semibold text-danger">
                            1 left
                          </span>
                        ) : null}
                      </p>
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {todayState === "done" ? (
                          <span className="text-label-sm text-muted">Done today</span>
                        ) : todayState === "skipped" ? (
                          <span className="text-label-sm text-muted">Skipped today</span>
                        ) : (
                          <>
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => logHabit.mutate({ habitId: habit.id, done: true })}
                            >
                              Tick
                            </Button>
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() =>
                                skipHabit.mutate({ habitId: habit.id, scope: "today" })
                              }
                            >
                              Skip
                            </Button>
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => setSkipUntilHabit(habit)}
                            >
                              Skip until…
                            </Button>
                          </>
                        )}
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => setEditor({ habit, key: habit.id })}
                        >
                          Edit
                        </Button>
                        <Button size="sm" variant="ghost" onClick={() => setToDelete(habit)}>
                          Delete
                        </Button>
                      </div>
                    </LongPress>
                  </Card>
                );
              })}
            </div>
          )}

          {ended.length ? (
            <section aria-label="Ended habits" className="flex flex-col gap-2">
              <h2 className="text-label-sm font-semibold tracking-[0.6px] text-muted uppercase">
                Ended
              </h2>
              {ended.map((habit) => (
                <div
                  key={habit.id}
                  className="flex items-center justify-between rounded-card border border-hairline bg-surface-1 px-3 py-2"
                >
                  <span className="text-body-sm text-ink">
                    {habit.name}{" "}
                    <span className="text-muted">
                      · best streak {habit.streak_best}d · ended {habit.ended_at ?? ""}
                    </span>
                  </span>
                  <Button size="sm" variant="secondary" onClick={() => setReactivateHabit(habit)}>
                    Reactivate
                  </Button>
                </div>
              ))}
            </section>
          ) : null}

          {archived.length ? (
            <details>
              <summary className="cursor-pointer text-label-sm text-muted">
                Archived ({archived.length})
              </summary>
              <ul className="mt-1 text-body-sm text-muted">
                {archived.map((h) => (
                  <li key={h.id}>
                    {h.name}
                    {h.archived_at ? ` · ended ${h.archived_at}` : ""}
                  </li>
                ))}
              </ul>
            </details>
          ) : null}
        </div>

        <Card className="hidden lg:block">
          <Section title="Under pressure — what happens">
            <ol className="list-decimal space-y-1.5 pl-5 text-body-sm text-ink">
              <li>
                The habit shrinks toward its minimum
                {habitDefaults?.["min_min"]
                  ? ` (${formatDuration(Number(habitDefaults["min_min"]), { compact: true })})`
                  : ""}{" "}
                — never displaced.
              </li>
              <li>You are notified before it compresses.</li>
              <li>Skipping frees the slot for the task that needs it.</li>
              <li>If none of that frees enough, the task is flagged — your call, in Decisions.</li>
            </ol>
          </Section>
        </Card>
      </div>

      {editor ? (
        <HabitEditor key={editor.key} habit={editor.habit} open onClose={() => setEditor(null)} />
      ) : null}

      <SkipUntilSheet
        habit={skipUntilHabit}
        open={skipUntilHabit !== null}
        onClose={() => setSkipUntilHabit(null)}
      />
      <ReactivateSheet
        habit={reactivateHabit}
        open={reactivateHabit !== null}
        onClose={() => setReactivateHabit(null)}
      />

      <ConfirmDialog
        open={toDelete !== null}
        onOpenChange={(o) => {
          if (!o) setToDelete(null);
        }}
        title={toDelete ? `Delete ${toDelete.name}?` : "Delete habit"}
        consequence={`${toDelete?.name ?? "This habit"} ends today. Future blocks are removed. Past occurrences stay in Insights. Nothing is marked missed.`}
        confirmLabel="Delete habit"
        destructive
        loading={remove.isPending}
        onConfirm={() => {
          if (!toDelete) return;
          remove.mutate({ habitId: toDelete.id }, { onSuccess: () => setToDelete(null) });
        }}
      />
    </div>
  );
}
