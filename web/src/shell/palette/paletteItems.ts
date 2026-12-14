import { NAV_ITEMS } from "@/shell/nav";

/**
 * The command palette's contents (WEB-06).
 *
 * Pure: it takes the three lists the screens already fetch and returns the items
 * to render, in the order the plan's mockup shows them. Keeping the building
 * here means the palette's tests do not need a dialog, a router or a network —
 * they assert what a query produces.
 *
 * Every item is an action, never a link with a handler bolted on: the palette
 * runs mutations (skip, done, defer, prayed) that must also work from the
 * keyboard, and a `<Link>` cannot.
 */

export type PaletteAction =
  | { kind: "navigate"; href: string }
  | { kind: "capture"; text?: string }
  | { kind: "review" }
  | { kind: "run-plan" }
  | { kind: "skip-habit"; habitId: string; scope: "today" | "until"; until?: string }
  | { kind: "log-habit"; habitId: string }
  | { kind: "task-done"; taskId: string }
  | { kind: "task-defer"; taskId: string }
  | { kind: "task-open"; taskId: string }
  | { kind: "pray-prayed"; prayerId: string };

export type PaletteItem = {
  /** Stable across renders, so cmdk can keep its selection. */
  id: string;
  label: string;
  group: string;
  /** The key hint shown on the right (`↵`, `⌥↵`, `⌘N`). */
  hint?: string;
  action: PaletteAction;
};

export type PaletteHabit = { id: string; name: string; doneToday?: boolean };
export type PaletteTask = { id: string; title: string };
export type PalettePrayer = { id: string; label: string; state: string };

/** Navigation, from the same table the rail renders. */
export function buildNavigationItems(): PaletteItem[] {
  return NAV_ITEMS.map((item) => ({
    id: `nav:${item.href}`,
    label: `Go to ${item.label}`,
    group: "Navigation",
    action: { kind: "navigate", href: item.href },
  }));
}

export function buildActionItems(): PaletteItem[] {
  return [
    {
      id: "action:capture",
      label: "Capture…",
      group: "Actions",
      hint: "⌘N",
      action: { kind: "capture" },
    },
    {
      id: "action:review",
      label: "Review plan changes",
      group: "Actions",
      hint: "⌘R",
      action: { kind: "review" },
    },
    {
      id: "action:run-plan",
      label: "Re-plan now",
      group: "Actions",
      action: { kind: "run-plan" },
    },
  ];
}

/**
 * The three skip variants, which is what "skip gym" has to list (WEB-06).
 *
 * "Until tomorrow" and "until end of week" both go through the same endpoint
 * with a different `until`; the day keys are computed by the caller, because
 * only it knows the settings timezone.
 */
export function buildHabitItems(
  habits: PaletteHabit[],
  days: { tomorrow: string; endOfWeek: string } | null,
): PaletteItem[] {
  return habits.flatMap((habit) => {
    const items: PaletteItem[] = [
      {
        id: `habit:${habit.id}:skip-today`,
        label: `Skip ${habit.name} today`,
        group: "Habits",
        hint: "↵",
        action: { kind: "skip-habit", habitId: habit.id, scope: "today" },
      },
    ];

    // Without the day keys — the prayers answer has not arrived, so "today" is
    // not known in the settings zone — only the variant that needs no date is
    // offered. Offering "until tomorrow" with a guessed date would skip the
    // wrong day.
    if (days) {
      items.push(
        {
          id: `habit:${habit.id}:skip-tomorrow`,
          label: `Skip ${habit.name} until tomorrow`,
          group: "Habits",
          hint: "⌥↵",
          action: { kind: "skip-habit", habitId: habit.id, scope: "until", until: days.tomorrow },
        },
        {
          id: `habit:${habit.id}:skip-week`,
          label: `Skip ${habit.name} until end of week`,
          group: "Habits",
          action: { kind: "skip-habit", habitId: habit.id, scope: "until", until: days.endOfWeek },
        },
      );
    }

    if (!habit.doneToday) {
      items.push({
        id: `habit:${habit.id}:log`,
        label: `Log ${habit.name}`,
        group: "Habits",
        action: { kind: "log-habit", habitId: habit.id },
      });
    }

    return items;
  });
}

export function buildTaskItems(tasks: PaletteTask[]): PaletteItem[] {
  return tasks.flatMap((task) => [
    {
      id: `task:${task.id}:done`,
      label: `Mark ${task.title} done`,
      group: "Tasks",
      action: { kind: "task-done", taskId: task.id },
    },
    {
      id: `task:${task.id}:defer`,
      label: `Defer ${task.title} to tomorrow`,
      group: "Tasks",
      action: { kind: "task-defer", taskId: task.id },
    },
    {
      id: `task:${task.id}:open`,
      label: `Open ${task.title}`,
      group: "Tasks",
      action: { kind: "task-open", taskId: task.id },
    },
  ]);
}

export function buildPrayerItems(prayers: PalettePrayer[]): PaletteItem[] {
  return prayers
    .filter((prayer) => prayer.state !== "prayed")
    .map((prayer) => ({
      id: `prayer:${prayer.id}:prayed`,
      label: `Mark ${prayer.label} prayed`,
      group: "Prayers",
      action: { kind: "pray-prayed", prayerId: prayer.id },
    }));
}

/**
 * Whether free text looks like a task rather than a search.
 *
 * The plan's example is "2h DBMS before fri": a duration, or a deadline word.
 * A false positive costs nothing — the item is offered first and the user can
 * pick something else — but a false negative means typing a whole task and
 * getting "No results", which is the one outcome the palette must not have.
 */
export function looksLikeTask(query: string): boolean {
  const text = query.trim();
  if (text.length < 3) return false;
  return (
    /\b\d+\s*(m|min|mins|minute|minutes|h|hr|hrs|hour|hours)\b/i.test(text) ||
    /\b(before|by|until|tomorrow|today|tonight|mon|tue|wed|thu|fri|sat|sun)\b/i.test(text)
  );
}

export type PaletteData = {
  habits: PaletteHabit[];
  tasks: PaletteTask[];
  prayers: PalettePrayer[];
  /** Null until the server has told us what "today" is in the settings zone. */
  days: { tomorrow: string; endOfWeek: string } | null;
};

export type PaletteContents = {
  /** The "+ Add task “…”" item, offered only for task-shaped text. */
  addTask: PaletteItem | null;
  items: PaletteItem[];
};

/**
 * Everything the palette shows for a query.
 *
 * With no query it is the plan's default list: actions, navigation, then the
 * day's habits, tasks and prayers. With a query, the items are filtered by label
 * and a task-shaped query puts "Add task" first.
 */
export function buildPalette(query: string, data: PaletteData): PaletteContents {
  const text = query.trim();
  const all = [
    ...buildActionItems(),
    ...buildNavigationItems(),
    ...buildHabitItems(data.habits, data.days),
    ...buildTaskItems(data.tasks),
    ...buildPrayerItems(data.prayers),
  ];

  const items = text
    ? all.filter((item) => item.label.toLowerCase().includes(text.toLowerCase()))
    : all;

  const addTask: PaletteItem | null =
    text && looksLikeTask(text)
      ? {
          id: "action:add-task",
          label: `Add task “${text}”`,
          group: "Actions",
          hint: "⌘N",
          action: { kind: "capture", text },
        }
      : null;

  return { addTask, items };
}
