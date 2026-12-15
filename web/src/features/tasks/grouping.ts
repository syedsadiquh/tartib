import type { components } from "@/api/schema";

export type Task = components["schemas"]["TaskOut"];

/** A task is overdue when its deadline has passed and it is still live work. */
export function isOverdue(task: Task, now: Date): boolean {
  return Boolean(
    task.deadline &&
    new Date(task.deadline).getTime() < now.getTime() &&
    task.state !== "done" &&
    task.state !== "skipped",
  );
}

export type TaskSection = { title: string; tasks: Task[] };

/**
 * The list's sections (plan 08 WEB-13): OVERDUE first, then the states that
 * need attention. Used for the unfiltered "All" tab; a specific tab renders
 * its own rows without re-grouping.
 */
export function groupTasks(tasks: Task[], now: Date): TaskSection[] {
  const sections: TaskSection[] = [];
  const push = (title: string, items: Task[]) => {
    if (items.length) sections.push({ title, tasks: items });
  };
  const overdue = tasks.filter((t) => isOverdue(t, now));
  const rest = tasks.filter((t) => !isOverdue(t, now));
  push("OVERDUE", overdue);
  push(
    "INBOX — NEEDS EST / PRIORITY / CALENDAR",
    rest.filter((t) => t.state === "inbox"),
  );
  push(
    "SCHEDULED",
    rest.filter((t) => ["scheduled", "in_progress", "partial"].includes(t.state)),
  );
  push(
    "BACKLOG",
    rest.filter((t) => t.state === "backlog"),
  );
  push(
    "DONE",
    rest.filter((t) => t.state === "done"),
  );
  push(
    "OTHER",
    rest.filter(
      (t) => !["inbox", "scheduled", "in_progress", "partial", "backlog", "done"].includes(t.state),
    ),
  );
  return sections;
}

/** Tomorrow at this time, for the defer gesture (the server owns the rest). */
export function tomorrowIso(now: Date = new Date()): string {
  return new Date(now.getTime() + 24 * 60 * 60_000).toISOString();
}
