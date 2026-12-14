/**
 * Query keys (WEB-04). One factory so a key is never spelled by hand: an
 * invalidate that says `qk.today()` cannot drift from the query that says
 * `qk.today()`, which is the usual way a mutation "works" but the screen does
 * not update.
 *
 * Everything below `all` shares the first element, so `qk.all` invalidates the
 * whole cache after a plan apply.
 */

export type TasksFilters = {
  tab?: string;
  status?: string;
  category?: string;
  q?: string;
};

export type LogFilters = {
  from?: string;
  to?: string;
  kind?: string;
};

const clean = <T extends Record<string, unknown>>(filters: T): T => {
  const entries = Object.entries(filters).filter(
    ([, value]) => value !== undefined && value !== "",
  );
  return Object.fromEntries(entries) as T;
};

export const qk = {
  all: ["tartib"] as const,

  me: () => [...qk.all, "me"] as const,

  today: () => [...qk.all, "today"] as const,
  week: (from: string) => [...qk.all, "week", from] as const,
  /** Prefix for every cached week; React Query matches prefixes, so one key
   *  invalidates every `?from=` a user has visited this session. */
  weekAll: () => [...qk.all, "week"] as const,
  plan: () => [...qk.all, "plan"] as const,

  tasks: (filters: TasksFilters = {}) => [...qk.all, "tasks", clean(filters)] as const,
  /** Prefix for every cached task list, whatever its filters. */
  tasksAll: () => [...qk.all, "tasks"] as const,
  task: (id: string) => [...qk.all, "task", id] as const,
  taskSubtasks: (id: string) => [...qk.all, "task", id, "subtasks"] as const,

  habits: () => [...qk.all, "habits"] as const,
  habit: (id: string) => [...qk.all, "habit", id] as const,

  prayers: (date: string) => [...qk.all, "prayers", date] as const,
  prayersWeek: () => [...qk.all, "prayers", "week"] as const,
  /** Prefix for every cached prayer day plus the week. */
  prayersAll: () => [...qk.all, "prayers"] as const,

  version: () => [...qk.all, "version"] as const,
  health: () => [...qk.all, "health"] as const,

  log: (filters: LogFilters = {}) => [...qk.all, "log", clean(filters)] as const,
  decisions: () => [...qk.all, "decisions"] as const,
  settings: () => [...qk.all, "settings"] as const,
  calendars: () => [...qk.all, "calendars"] as const,
  dayOverrides: () => [...qk.all, "day-overrides"] as const,
} as const;

/**
 * What a mutation invalidates. Kept here so every hook agrees: the plan and the
 * two timeline views are derived from the same schedule, so a change to one
 * always invalidates all three plus the entity it touched.
 */
export const affectedByScheduleChange = (entity?: readonly unknown[]) => {
  const base = [qk.today(), qk.weekAll(), qk.plan()];
  return entity ? [...base, entity] : base;
};
