"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ComponentProps } from "react";
import { cn } from "@/lib/cn";
import { TAB_ITEMS } from "./nav";

/**
 * `Link`'s `href` is narrowed by `typedRoutes` to the routes that exist at build
 * time. The nav table is plain data (it is also the palette's source), so the
 * narrowing happens here, once, instead of on every item.
 */
type NavHref = ComponentProps<typeof Link>["href"];

/**
 * The mobile tab bar (WEB-03 §3.3): Today · Week · Tasks · Habits · Prayer.
 *
 * Five destinations, not nine — Insights, Log, Decisions and Settings live behind
 * the avatar sheet. The bar sits above the safe area so the home indicator never
 * covers a tab.
 */
export function TabBar() {
  const pathname = usePathname();

  return (
    <nav
      data-testid="tab-bar"
      aria-label="Main"
      className="fixed inset-x-0 bottom-0 z-30 border-t border-hairline bg-surface-1/95 pb-[env(safe-area-inset-bottom)] backdrop-blur"
    >
      <ul className="grid grid-cols-5">
        {TAB_ITEMS.map((item) => {
          const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
          const Icon = item.icon;
          return (
            <li key={item.href}>
              <Link
                href={item.href as NavHref}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "flex h-14 flex-col items-center justify-center gap-1 text-label-sm",
                  active ? "text-ink" : "text-muted",
                )}
              >
                <Icon aria-hidden className="size-5" />
                <span>{item.label}</span>
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
