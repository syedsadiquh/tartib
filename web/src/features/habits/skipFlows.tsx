"use client";

import { useState } from "react";
import { Button, Sheet, Skeleton, formatDuration } from "@/design/components";
import { useReactivateHabit, useSkipHabit, useSkipPreview } from "@/api/hooks/useHabitActions";
import { useTimezone } from "@/api/hooks/useMe";
import { fmtDay, fmtRange, todayKey } from "@/lib/time";
import { cn } from "@/lib/cn";
import type { Habit } from "./index";

function addDays(key: string, days: number): string {
  const date = new Date(`${key}T12:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

function endOfWeek(key: string): string {
  const isoWeekday = ((new Date(`${key}T12:00:00Z`).getUTCDay() + 6) % 7) + 1;
  return addDays(key, 7 - isoWeekday);
}

/**
 * Skip-until sheet (WEB-18): quick picks, then the server's consequence
 * preview — occurrences in the span, whether this ends the streak and on
 * which day, and the blocks it frees — before anything is confirmed.
 */
export function SkipUntilSheet({
  habit,
  open,
  onClose,
}: {
  habit: Habit | null;
  open: boolean;
  onClose: () => void;
}) {
  const timeZone = useTimezone();
  const today = todayKey(timeZone);
  const [until, setUntil] = useState(() => addDays(today, 1));
  const preview = useSkipPreview(habit?.id, open && habit ? until : undefined);
  const skip = useSkipHabit();

  const picks = [
    { label: "Tomorrow", value: addDays(today, 1) },
    { label: "End of week", value: endOfWeek(today) },
    { label: "Next week", value: addDays(today, 7) },
  ];

  return (
    <Sheet
      open={open}
      onOpenChange={(o) => {
        if (!o) onClose();
      }}
      title={habit ? `Skip ${habit.name} until…` : "Skip until…"}
      description="The consequence is shown before anything is confirmed."
    >
      <div className="flex flex-col gap-3">
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Skip until">
          {picks.map((pick) => (
            <button
              key={pick.label}
              type="button"
              aria-pressed={until === pick.value}
              onClick={() => setUntil(pick.value)}
              className={cn(
                "rounded-full px-3 py-1.5 text-label-md font-medium",
                until === pick.value
                  ? "bg-primary text-on-primary"
                  : "bg-surface-2 text-muted hover:text-ink",
              )}
            >
              {pick.label}
            </button>
          ))}
        </div>
        <label className="flex flex-col gap-1">
          <span className="text-label-sm font-semibold tracking-[0.6px] text-muted uppercase">
            Pick a date
          </span>
          <input
            aria-label="Skip until date"
            type="date"
            value={until}
            min={today}
            onChange={(e) => setUntil(e.target.value)}
            className="h-9 w-full rounded-control border border-hairline bg-surface-2 px-2 text-body-sm text-ink"
          />
        </label>

        {preview.isLoading ? (
          <Skeleton lines={3} />
        ) : preview.isError || !preview.data ? (
          <p className="text-body-sm text-danger">Could not preview this skip.</p>
        ) : (
          <div
            className={cn(
              "rounded-card border p-3",
              preview.data.will_end_streak
                ? "border-danger/40 bg-danger/10"
                : "border-hairline bg-surface-1",
            )}
          >
            <p className="text-body-sm text-ink">{preview.data.message}</p>
            <p
              className={cn(
                "mt-1 text-label-sm",
                preview.data.will_end_streak ? "font-semibold text-danger" : "text-muted",
              )}
            >
              {preview.data.occurrences_in_span} occurrence
              {preview.data.occurrences_in_span === 1 ? "" : "s"} in this span
              {preview.data.will_end_streak && preview.data.ends_on
                ? ` — ends your ${preview.data.streak_now}-day streak on ${fmtDay(preview.data.ends_on, timeZone)}`
                : ""}
            </p>
            {preview.data.frees.length ? (
              <ul className="mt-1 text-label-sm text-muted">
                {preview.data.frees.map((free, i) => (
                  <li key={i}>{fmtRange(free.start, free.end, timeZone)} freed</li>
                ))}
              </ul>
            ) : null}
          </div>
        )}

        <div className="flex justify-end gap-2 border-t border-hairline pt-3">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="button"
            variant={preview.data?.will_end_streak ? "danger" : "primary"}
            disabled={!preview.data || skip.isPending}
            loading={skip.isPending}
            onClick={() => {
              if (!habit) return;
              skip.mutate(
                { habitId: habit.id, scope: "until", until },
                { onSuccess: () => onClose() },
              );
            }}
          >
            {preview.data?.will_end_streak ? "Skip and end streak" : "Skip habit"}
          </Button>
        </div>
      </div>
    </Sheet>
  );
}

/**
 * Reactivate sheet (WEB-18): what the streak was, then today-or-tomorrow.
 * Past data is never deleted by reactivating.
 */
export function ReactivateSheet({
  habit,
  open,
  onClose,
}: {
  habit: Habit | null;
  open: boolean;
  onClose: () => void;
}) {
  const timeZone = useTimezone();
  const today = todayKey(timeZone);
  const [start, setStart] = useState<"today" | "tomorrow">("today");
  const reactivate = useReactivateHabit();

  return (
    <Sheet
      open={open}
      onOpenChange={(o) => {
        if (!o) onClose();
      }}
      title={habit ? `Reactivate ${habit.name}` : "Reactivate habit"}
      description="The streak restarts at 0; your history stays."
    >
      <div className="flex flex-col gap-3">
        {habit ? (
          <p className="text-body-sm text-muted">
            Best streak {habit.streak_best}d ·{" "}
            {formatDuration(habit.compressions_this_week, { compact: true })} compressed this week
            {habit.ended_at ? ` · ended ${fmtDay(habit.ended_at, timeZone)}` : ""}
          </p>
        ) : null}

        <div className="flex flex-col gap-2" role="radiogroup" aria-label="Reactivate from">
          <label className="flex gap-2 rounded-card border border-hairline bg-surface-1 p-3 text-body-sm text-ink">
            <input
              type="radio"
              name="reactivate-start"
              checked={start === "today"}
              onChange={() => setStart("today")}
              className="mt-0.5 accent-[var(--primary)]"
            />
            <span>
              Reactivate from today
              <span className="block text-muted">
                Schedules tonight
                {habit?.ideal_time ? ` around ${habit.ideal_time.slice(0, 5)}` : ""} if a slot
                exists.
              </span>
            </span>
          </label>
          <label className="flex gap-2 rounded-card border border-hairline bg-surface-1 p-3 text-body-sm text-ink">
            <input
              type="radio"
              name="reactivate-start"
              checked={start === "tomorrow"}
              onChange={() => setStart("tomorrow")}
              className="mt-0.5 accent-[var(--primary)]"
            />
            <span>
              Reactivate from tomorrow
              <span className="block text-muted">
                Starts fresh {fmtDay(addDays(today, 1), timeZone)}.
              </span>
            </span>
          </label>
        </div>

        <p className="text-label-sm text-muted">
          Past data is never deleted — occurrences, your best streak and compressions stay in
          Insights.
        </p>

        <div className="flex justify-end gap-2 border-t border-hairline pt-3">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="button"
            disabled={!habit || reactivate.isPending}
            loading={reactivate.isPending}
            onClick={() => {
              if (!habit) return;
              reactivate.mutate({ habitId: habit.id, start }, { onSuccess: () => onClose() });
            }}
          >
            Reactivate
          </Button>
        </div>
      </div>
    </Sheet>
  );
}
