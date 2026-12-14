"use client";

import { Command } from "cmdk";
import { usePathname } from "next/navigation";
import { useMemo, useState } from "react";
import { addDays } from "date-fns";
import { useHabits } from "@/api/hooks/useHabits";
import { useLogHabit, useSkipHabit } from "@/api/hooks/useHabitActions";
import { usePrayers } from "@/api/hooks/usePrayers";
import { useMarkPrayed } from "@/api/hooks/usePrayerActions";
import { useRunPlan } from "@/api/hooks/usePlanActions";
import { useTasks } from "@/api/hooks/useTasks";
import { useSetTaskState } from "@/api/hooks/useTaskActions";
import { useDeferTask } from "@/api/hooks/useDeferTask";
import { useTimezone, useWeekStartsOn } from "@/api/hooks/useMe";
import { dayKey, startOfWeek, toZoned } from "@/lib/time";
import { useNavigate } from "@/shell/useNavigate";
import {
  buildPalette,
  type PaletteAction,
  type PaletteData,
  type PaletteItem,
} from "./paletteItems";

/**
 * The command palette (WEB-06, §0.1): ⌘K does everything.
 *
 * `cmdk` owns the dialog, the keyboard model and the highlighting; this file owns
 * the contents and what running an item means. The item list is built by
 * `paletteItems.ts`, so what a query produces is testable without a dialog.
 *
 * Filtering is ours (`shouldFilter={false}`) rather than cmdk's fuzzy scorer: the
 * palette has to show "Add task “2h DBMS before fri”" as the *first* item for
 * task-shaped text, and a scorer that ranks by match quality cannot express that.
 */
export function Palette({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const [query, setQuery] = useState("");
  const pathname = usePathname();
  const timezone = useTimezone();
  const weekStartsOn = useWeekStartsOn();
  const navigate = useNavigate();

  const habits = useHabits();
  const tasks = useTasks({ status: "open" });
  const prayers = usePrayers();

  const skipHabit = useSkipHabit();
  const logHabit = useLogHabit();
  const markPrayed = useMarkPrayed();
  const setTaskState = useSetTaskState();
  const deferTask = useDeferTask();
  const runPlan = useRunPlan();

  const data: PaletteData = useMemo(() => {
    // "Today" comes from the prayers answer, not from `Date.now()`: the server
    // computes it in the settings zone, and calling the clock during render is
    // both impure and wrong at the zone's midnight.
    const today = prayers.data?.date ?? null;
    const days = today
      ? {
          tomorrow: dayKey(addDays(toZoned(`${today}T00:00:00`, timezone), 1), timezone),
          endOfWeek: dayKey(
            addDays(toZoned(`${startOfWeek(today, weekStartsOn, timezone)}T00:00:00`, timezone), 6),
            timezone,
          ),
        }
      : null;
    return {
      habits: (habits.data?.active ?? []).map((habit) => ({
        id: habit.id,
        name: habit.name,
        doneToday: habit.today?.occurrence_state === "done",
      })),
      tasks: (tasks.data?.items ?? []).slice(0, 8).map((task) => ({
        id: task.id,
        title: task.title,
      })),
      prayers: (prayers.data?.prayers ?? []).map((prayer) => ({
        id: prayer.id,
        label: prayer.label,
        state: prayer.state,
      })),
      days,
    };
  }, [habits.data, tasks.data, prayers.data, timezone, weekStartsOn]);

  const { addTask, items } = useMemo(() => buildPalette(query, data), [query, data]);

  const close = () => {
    setQuery("");
    onOpenChange(false);
  };

  const run = (action: PaletteAction) => {
    close();
    switch (action.kind) {
      case "navigate":
        navigate(action.href);
        return;
      case "capture":
        navigate(
          action.text
            ? `${pathname}?capture=1&text=${encodeURIComponent(action.text)}`
            : `${pathname}?capture=1`,
        );
        return;
      case "review":
        navigate(`${pathname}?review=1`);
        return;
      case "run-plan":
        runPlan.mutate();
        return;
      case "skip-habit":
        skipHabit.mutate({ habitId: action.habitId, scope: action.scope, until: action.until });
        return;
      case "log-habit":
        logHabit.mutate({ habitId: action.habitId, done: true });
        return;
      case "task-done":
        setTaskState.mutate({ taskId: action.taskId, state: "done" });
        return;
      case "task-defer":
        // Deferring needs the same day key the skip variants need; without it
        // the item is not offered, so this branch cannot fire blind.
        if (data.days) deferTask.mutate({ taskId: action.taskId, until: data.days.tomorrow });
        return;
      case "task-open":
        navigate(`/tasks?open=${action.taskId}`);
        return;
      case "pray-prayed":
        markPrayed.mutate({ prayerId: action.prayerId });
        return;
    }
  };

  // Grouped in render order: the add-task item first, then the plan's sections.
  const groups = useMemo(() => {
    const order = ["Actions", "Navigation", "Habits", "Tasks", "Prayers"];
    const buckets = new Map<string, PaletteItem[]>();
    for (const item of items) {
      const bucket = buckets.get(item.group) ?? [];
      bucket.push(item);
      buckets.set(item.group, bucket);
    }
    return order
      .filter((group) => buckets.has(group))
      .map((group) => ({
        group,
        items: buckets.get(group) ?? [],
      }));
  }, [items]);

  return (
    <Command.Dialog
      open={open}
      onOpenChange={(next) => (next ? onOpenChange(true) : close())}
      label="Command palette"
      shouldFilter={false}
      data-testid="palette"
      className="fixed left-1/2 top-[15%] z-50 w-[min(640px,calc(100vw-2rem))] -translate-x-1/2 overflow-hidden rounded-panel border border-hairline bg-surface-1 shadow-card"
      overlayClassName="fixed inset-0 z-40 bg-black/50"
    >
      <Command.Input
        value={query}
        onValueChange={setQuery}
        autoFocus
        placeholder="Search or type a task…"
        className="w-full border-b border-hairline bg-transparent px-4 py-3 text-body-md outline-none placeholder:text-faint"
      />

      <Command.List className="max-h-[60vh] overflow-y-auto p-2">
        <Command.Empty className="px-3 py-6 text-center text-body-sm text-muted">
          No results. Type a task like “2h DBMS before fri” to add one.
        </Command.Empty>

        {addTask && (
          <Command.Item
            key={addTask.id}
            value={addTask.id}
            onSelect={() => run(addTask.action)}
            className="flex cursor-pointer items-center justify-between gap-3 rounded-control px-3 py-2 text-body-sm data-[selected=true]:bg-surface-2"
          >
            <span className="text-amber">{addTask.label}</span>
            <span className="font-mono text-mono-sm text-faint">{addTask.hint}</span>
          </Command.Item>
        )}

        {groups.map(({ group, items: groupItems }) => (
          <Command.Group
            key={group}
            heading={group}
            className="mt-2 [&_[cmdk-group-heading]]:px-3 [&_[cmdk-group-heading]]:py-1 [&_[cmdk-group-heading]]:font-mono [&_[cmdk-group-heading]]:text-mono-sm [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:text-faint"
          >
            {groupItems.map((item) => (
              <Command.Item
                key={item.id}
                value={item.id}
                onSelect={() => run(item.action)}
                className="flex cursor-pointer items-center justify-between gap-3 rounded-control px-3 py-2 text-body-sm text-muted data-[selected=true]:bg-surface-2 data-[selected=true]:text-ink"
              >
                <span>{item.label}</span>
                {item.hint && (
                  <span className="font-mono text-mono-sm text-faint">{item.hint}</span>
                )}
              </Command.Item>
            ))}
          </Command.Group>
        ))}
      </Command.List>
    </Command.Dialog>
  );
}
