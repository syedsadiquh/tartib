"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ComponentProps } from "react";
import { Moon, Sun } from "lucide-react";
import { cn } from "@/lib/cn";
import { useDecisions } from "@/api/hooks/useDecisions";
import { useThemeMode } from "@/lib/theme";
import { NAV_ITEMS } from "./nav";
import { PrecedenceRail } from "./PrecedenceRail";
import { SurfacePanel } from "@/design/components";

/** `typedRoutes` narrows `href` to the routes that exist at build time; the nav
 *  table is plain data, so the narrowing happens here once. */
type NavHref = ComponentProps<typeof Link>["href"];

/**
 * The desktop rail (WEB-03 §3.2; frames: a 220×1024 panel with a 17px inset).
 *
 * The frames show one flat list — no group headings — with the brand mark and a
 * theme toggle in the top row, and the priority order above a divider at the
 * foot. 220 px with labels, 56 px with icons below 1100 px; the collapse is a
 * prop rather than a media query inside the component so the shell owns the
 * breakpoint decision and the rail stays renderable in a test at any width.
 */
export function Rail({ collapsed = false }: { collapsed?: boolean }) {
  const pathname = usePathname();
  const decisions = useDecisions();
  const { theme, setMode } = useThemeMode();
  const decisionsCount = decisions.data
    ? decisions.data.flags.length + decisions.data.agent_proposals_pending
    : 0;
  const nextMode = theme === "dark" ? "light" : "dark";

  return (
    <nav
      data-testid="rail"
      aria-label="Main"
      className={cn("flex h-full shrink-0 flex-col", collapsed ? "w-14" : "w-[220px]")}
    >
      <SurfacePanel radius={22} shadow="soft" outerClassName="flex min-h-0 flex-1 flex-col">
        <div
          className={cn(
            "flex items-center gap-2 pt-[17px]",
            collapsed ? "justify-center px-0" : "px-[17px]",
          )}
        >
          <span
            aria-hidden
            className="flex size-8 shrink-0 items-center justify-center rounded-control bg-surface-2 text-[15px] text-amber"
          >
            ◈
          </span>
          {!collapsed && (
            <span className="text-headline-md font-semibold tracking-tight text-ink">Tartib</span>
          )}
          {!collapsed && (
            <button
              type="button"
              aria-label={`Switch to ${nextMode} theme`}
              onClick={() => setMode(nextMode)}
              className="ml-auto flex size-8 items-center justify-center rounded-control text-muted transition-colors hover:bg-surface-2 hover:text-ink"
            >
              {theme === "dark" ? (
                <Sun aria-hidden className="size-4" />
              ) : (
                <Moon aria-hidden className="size-4" />
              )}
            </button>
          )}
        </div>

        <div
          className={cn("min-h-0 flex-1 overflow-y-auto pt-5", collapsed ? "px-2" : "px-[17px]")}
        >
          <ul className="flex flex-col gap-1">
            {NAV_ITEMS.map((item) => {
              const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
              const Icon = item.icon;
              const showCount = item.count === "decisions" && decisionsCount > 0;
              return (
                <li key={item.href}>
                  <Link
                    href={item.href as NavHref}
                    aria-current={active ? "page" : undefined}
                    title={collapsed ? item.label : undefined}
                    className={cn(
                      "flex h-9 items-center gap-2.5 rounded-control px-3 text-body-md transition-colors",
                      active
                        ? "bg-surface-2 font-medium text-ink"
                        : "text-muted hover:bg-surface-2 hover:text-ink",
                      collapsed && "justify-center px-0",
                    )}
                  >
                    <Icon aria-hidden className="size-[18px] shrink-0" />
                    {collapsed ? (
                      <span className="sr-only">{item.label}</span>
                    ) : (
                      <span className="truncate">{item.label}</span>
                    )}
                    {showCount ? (
                      <span
                        aria-label={`${decisionsCount} decisions waiting`}
                        className="ml-auto flex h-[21px] min-w-[23px] items-center justify-center rounded-full bg-danger px-2 text-label-sm font-semibold text-white tabular-nums"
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

        <PrecedenceRail pathname={pathname} collapsed={collapsed} />
      </SurfacePanel>
    </nav>
  );
}
