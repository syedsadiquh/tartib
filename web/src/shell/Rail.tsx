"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ComponentProps } from "react";
import { cn } from "@/lib/cn";
import { useDecisions } from "@/api/hooks/useDecisions";
import { NAV_ITEMS, RAIL_GROUPS } from "./nav";
import { PrecedenceRail } from "./PrecedenceRail";
import { SquirclePanel } from "@/design/components";

/** `typedRoutes` narrows `href` to the routes that exist at build time; the nav
 *  table is plain data, so the narrowing happens here once. */
type NavHref = ComponentProps<typeof Link>["href"];

/**
 * The desktop rail (WEB-03 §3.2).
 *
 * 220 px with labels, 56 px with icons below 1100 px. The collapse is a prop
 * rather than a media query inside the component so the shell owns the
 * breakpoint decision and the rail stays renderable in a test at any width.
 */
export function Rail({ collapsed = false }: { collapsed?: boolean }) {
  const pathname = usePathname();
  const decisions = useDecisions();
  const decisionsCount = decisions.data
    ? decisions.data.flags.length + decisions.data.agent_proposals_pending
    : 0;
  return (
    <nav
      data-testid="rail"
      aria-label="Main"
      className={cn("flex h-full shrink-0 flex-col", collapsed ? "w-14" : "w-60")}
    >
      <SquirclePanel radius={22} className="flex min-h-0 flex-1 flex-col">
        <div
          className={cn(
            "flex h-[52px] items-center gap-2 px-4",
            collapsed && "justify-center px-0",
          )}
        >
          <span aria-hidden className="text-amber">
            ◈
          </span>
          {!collapsed && <span className="text-title-sm font-semibold tracking-tight">Tartib</span>}
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto px-2 py-2">
          {RAIL_GROUPS.map((group) => {
            const items = NAV_ITEMS.filter((item) => item.group === group.key);
            if (items.length === 0) return null;
            return (
              <div key={group.key} className="mb-4 last:mb-0">
                {group.label && !collapsed && (
                  <h2 className="mb-1 px-2 font-mono text-mono-sm uppercase tracking-wide text-faint">
                    {group.label}
                  </h2>
                )}
                <ul className="flex flex-col gap-0.5">
                  {items.map((item) => {
                    const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
                    const Icon = item.icon;
                    return (
                      <li key={item.href}>
                        <Link
                          href={item.href as NavHref}
                          aria-current={active ? "page" : undefined}
                          title={collapsed ? item.label : undefined}
                          className={cn(
                            "flex h-9 items-center gap-2.5 rounded-control px-2 text-body-sm transition-colors",
                            active
                              ? "bg-surface-2 font-medium text-ink"
                              : "text-muted hover:bg-surface-2 hover:text-ink",
                            collapsed && "justify-center px-0",
                          )}
                        >
                          <Icon aria-hidden className="size-4 shrink-0" />
                          {collapsed ? (
                            <span className="sr-only">{item.label}</span>
                          ) : (
                            <span>{item.label}</span>
                          )}
                          {item.count === "decisions" && decisionsCount > 0 ? (
                            <span
                              aria-label={`${decisionsCount} decisions waiting`}
                              className="ml-auto rounded-full bg-danger px-1.5 text-label-sm font-semibold text-white tabular-nums"
                            >
                              {decisionsCount}
                            </span>
                          ) : null}
                        </Link>
                      </li>
                    );
                  })}
                </ul>
              </div>
            );
          })}
        </div>

        <PrecedenceRail pathname={pathname} collapsed={collapsed} />
      </SquirclePanel>
    </nav>
  );
}
