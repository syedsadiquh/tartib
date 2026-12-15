import {
  BarChart3,
  CalendarDays,
  CalendarRange,
  CircleCheckBig,
  History,
  Moon,
  Repeat,
  Scale,
  SlidersHorizontal,
  type LucideIcon,
} from "lucide-react";

/**
 * Navigation (WEB-03, plan 07 §3.2). One table for the rail, the tab bar and
 * (later) the command palette: three lists that drift apart is how a route ends
 * up reachable on the phone and missing on the desktop.
 *
 * `group` is the rail's sectioning; the tab bar takes the first five items of
 * `plan` + `anchor`, which is why the order here is the order there.
 */
export type NavGroup = "plan" | "anchor" | "system";

export type NavItem = {
  href: string;
  label: string;
  icon: LucideIcon;
  group: NavGroup;
  /** Mobile tab bar membership — the plan's five: Today, Week, Tasks, Habits, Prayer. */
  tab?: boolean;
  /** Where the count in the rail's trailing badge comes from, if anywhere. */
  count?: "tasks" | "decisions";
};

export const NAV_ITEMS: readonly NavItem[] = [
  { href: "/today", label: "Today", icon: CalendarDays, group: "plan", tab: true },
  { href: "/week", label: "Week", icon: CalendarRange, group: "plan", tab: true },
  {
    href: "/tasks",
    label: "Tasks",
    icon: CircleCheckBig,
    group: "plan",
    tab: true,
    count: "tasks",
  },
  { href: "/habits", label: "Habits", icon: Repeat, group: "plan", tab: true },
  { href: "/prayers", label: "Prayers", icon: Moon, group: "anchor", tab: true },
  { href: "/insights", label: "Insights", icon: BarChart3, group: "anchor" },
  { href: "/log", label: "Log", icon: History, group: "anchor" },
  { href: "/decisions", label: "Decisions", icon: Scale, group: "anchor", count: "decisions" },
  { href: "/settings", label: "Settings", icon: SlidersHorizontal, group: "system" },
];

export const TAB_ITEMS = NAV_ITEMS.filter((item) => item.tab);

export const RAIL_GROUPS: { key: NavGroup; label: string | null }[] = [
  { key: "plan", label: "Plan" },
  { key: "anchor", label: "Anchor" },
  { key: "system", label: null },
];

/**
 * The precedence palette (SET-5, FR-2).
 *
 * Colours come from the design tokens, so the rail's swatches match the block
 * colours on the timeline — a precedence list in different colours teaches the
 * wrong association.
 */
export const PRECEDENCE_META: Record<string, { label: string; color: string }> = {
  meetings: { label: "Meetings", color: "var(--color-meeting)" },
  prayers: { label: "Prayers", color: "var(--color-prayer)" },
  office_hours: { label: "Office hours", color: "var(--color-slateblock)" },
  pinned: { label: "Pinned", color: "var(--color-pinned)" },
  habits: { label: "Habits", color: "var(--color-habit)" },
  tasks: { label: "Tasks", color: "var(--color-task)" },
  backlog: { label: "Backlog", color: "var(--color-muted)" },
};

/** Which precedence row the current route is about, for the rail's highlight. */
export function precedenceForRoute(pathname: string): string | null {
  if (pathname.startsWith("/tasks")) return "tasks";
  if (pathname.startsWith("/habits")) return "habits";
  if (pathname.startsWith("/prayers")) return "prayers";
  if (pathname.startsWith("/week") || pathname.startsWith("/today")) return null;
  return null;
}
