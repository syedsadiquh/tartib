"use client";

import { Archive, Briefcase, ListTodo, Moon, Pin, Repeat, Users } from "lucide-react";
import { useSettings } from "@/api/hooks/useMe";
import { cn } from "@/lib/cn";
import { PRECEDENCE_META, precedenceForRoute } from "./nav";

const PRECEDENCE_ICONS = {
  meetings: Users,
  prayers: Moon,
  office_hours: Briefcase,
  pinned: Pin,
  habits: Repeat,
  tasks: ListTodo,
  backlog: Archive,
} as const;

/**
 * The precedence list at the rail's foot (FR-2, WEB-03).
 *
 * It reads the order from `GET /api/v1/settings` rather than from a constant:
 * precedence is the user's own ordering, and a rail that shows the shipped
 * default while the engine uses the edited one is worse than no list at all.
 *
 * The row relevant to the current screen is highlighted, so "why did the meeting
 * win" is answerable from where the user is standing.
 */

export function readPrecedence(settings: Record<string, unknown> | undefined): string[] {
  const section = settings?.["precedence"] as { order?: unknown } | undefined;
  if (!Array.isArray(section?.order)) return [];
  return section.order.filter((item): item is string => typeof item === "string");
}

export type PrecedenceRailProps = {
  pathname: string;
  collapsed?: boolean;
  className?: string;
};

export function PrecedenceRail({ pathname, collapsed = false, className }: PrecedenceRailProps) {
  const { data } = useSettings();
  const order = readPrecedence(data);
  const highlighted = precedenceForRoute(pathname);

  if (order.length === 0) return null;

  return (
    <section
      aria-label="Precedence"
      data-testid="precedence-rail"
      className={cn(
        "max-h-[42vh] min-h-0 overflow-y-auto border-t border-hairline px-3 py-3",
        className,
      )}
    >
      {!collapsed && (
        <h2 className="mb-2 px-2 font-mono text-mono-sm uppercase tracking-wide text-faint">
          Priority order
        </h2>
      )}
      <ol className="flex flex-col gap-1">
        {order.map((item, index) => {
          const meta = PRECEDENCE_META[item];
          const isHighlighted = item === highlighted;
          const Icon = PRECEDENCE_ICONS[item as keyof typeof PRECEDENCE_ICONS] ?? Archive;
          return (
            <li
              key={item}
              data-testid="precedence-row"
              data-item={item}
              data-highlighted={isHighlighted ? "true" : undefined}
              className={cn(
                "flex items-center gap-2 rounded-control px-2 py-1 text-body-sm",
                isHighlighted ? "bg-surface-2 text-ink" : "text-muted",
                collapsed && "justify-center px-0",
              )}
            >
              <Icon
                aria-hidden
                className="size-4 shrink-0"
                style={{ color: meta?.color ?? "var(--color-muted)" }}
              />
              {!collapsed && (
                <>
                  <span className="truncate">{meta?.label ?? item}</span>
                  <span className="ml-auto font-mono text-mono-sm text-faint">{index + 1}</span>
                </>
              )}
              {collapsed && <span className="sr-only">{meta?.label ?? item}</span>}
            </li>
          );
        })}
      </ol>
    </section>
  );
}
