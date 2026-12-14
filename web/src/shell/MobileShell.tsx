"use client";

import Link from "next/link";
import { useState } from "react";
import type { ComponentProps, ReactNode } from "react";
import { Menu, Plus } from "lucide-react";
import { Sheet } from "@/design/components";
import { cn } from "@/lib/cn";
import { NAV_ITEMS } from "./nav";
import { TabBar } from "./TabBar";
import { useNavigate, withFlag } from "./useNavigate";

type NavHref = ComponentProps<typeof Link>["href"];

/**
 * Mobile shell (WEB-03 §3.3): large title, avatar sheet, floating capture
 * button, five tabs.
 *
 * The avatar sheet is where the four destinations the tab bar cannot hold live —
 * Insights, Log, Decisions and Settings — because a sixth tab would make every
 * tab narrower than a thumb.
 */
export function MobileShell({
  title,
  subtitle,
  pathname,
  children,
}: {
  title: string;
  subtitle?: string;
  pathname: string;
  children: ReactNode;
}) {
  const [menuOpen, setMenuOpen] = useState(false);
  const navigate = useNavigate();
  const overflow = NAV_ITEMS.filter((item) => !item.tab);

  return (
    <div data-testid="mobile-shell" className="flex min-h-dvh w-full flex-col bg-canvas">
      <header className="flex items-start gap-3 px-5 pt-[calc(env(safe-area-inset-top)+1rem)] pb-3">
        <button
          type="button"
          aria-label="More"
          onClick={() => setMenuOpen(true)}
          className="mt-1 grid size-9 place-items-center rounded-full border border-hairline bg-surface-1 text-muted"
        >
          <Menu aria-hidden className="size-4" />
        </button>
        <div className="min-w-0 flex-1">
          <h1 className="truncate text-headline-lg font-semibold tracking-tight">{title}</h1>
          {subtitle && <p className="truncate text-label-sm text-muted">{subtitle}</p>}
        </div>
      </header>

      <main className="flex-1 pb-[calc(env(safe-area-inset-bottom)+5rem)]">{children}</main>

      <button
        type="button"
        aria-label="Capture"
        onClick={() => navigate(withFlag(pathname, "capture"))}
        className={cn(
          "fixed bottom-[calc(env(safe-area-inset-bottom)+4.5rem)] right-4 z-30",
          "grid size-14 place-items-center rounded-full bg-amber text-on-warning shadow-card",
        )}
      >
        <Plus aria-hidden className="size-6" />
      </button>

      <TabBar />

      <Sheet open={menuOpen} onOpenChange={setMenuOpen} side="bottom" title="More">
        <ul className="flex flex-col gap-1 p-3">
          {overflow.map((item) => {
            const Icon = item.icon;
            return (
              <li key={item.href}>
                <Link
                  href={item.href as NavHref}
                  onClick={() => setMenuOpen(false)}
                  className="flex h-11 items-center gap-3 rounded-control px-3 text-body-md text-muted hover:bg-surface-2 hover:text-ink"
                >
                  <Icon aria-hidden className="size-4" />
                  {item.label}
                </Link>
              </li>
            );
          })}
        </ul>
      </Sheet>
    </div>
  );
}
