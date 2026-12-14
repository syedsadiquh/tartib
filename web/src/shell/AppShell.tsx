"use client";

import { usePathname } from "next/navigation";
import { useState } from "react";
import type { ReactNode } from "react";
import { DesktopShell } from "./DesktopShell";
import { MobileShell } from "./MobileShell";
import { OfflineBanner } from "./OfflineBanner";
import { NAV_ITEMS } from "./nav";
import { ShortcutsHelp } from "./ShortcutsHelp";
import { useBreakpoint, useRailCollapsed } from "./useBreakpoint";
import { useNavigate } from "./useNavigate";
import { GOTO_PATHS, useShortcuts } from "./useShortcuts";

/**
 * The shell (WEB-03): picks the layout by viewport, binds the global shortcuts,
 * and titles the page from the same nav table the rail renders.
 *
 * Both shells are mounted from one component rather than from CSS, because the
 * two have different DOM shapes — a rail and a tab bar are not the same markup
 * at two widths, and hiding one with `display: none` leaves both in the
 * accessibility tree.
 */

function titleFor(pathname: string): { title: string; subtitle?: string } {
  const match = NAV_ITEMS.filter(
    (item) => pathname === item.href || pathname.startsWith(`${item.href}/`),
  ).sort((a, b) => b.href.length - a.href.length)[0];
  return { title: match?.label ?? "Tartib" };
}

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const mode = useBreakpoint();
  const railCollapsed = useRailCollapsed();
  const navigate = useNavigate();
  const [helpOpen, setHelpOpen] = useState(false);

  useShortcuts({
    palette: () => navigate(`${pathname}?palette=1`),
    capture: () => navigate(`${pathname}?capture=1`),
    review: () => navigate(`${pathname}?review=1`),
    help: () => setHelpOpen(true),
    "goto:today": () => navigate(GOTO_PATHS["goto:today"]),
    "goto:week": () => navigate(GOTO_PATHS["goto:week"]),
    "goto:tasks": () => navigate(GOTO_PATHS["goto:tasks"]),
    "goto:habits": () => navigate(GOTO_PATHS["goto:habits"]),
    "goto:prayers": () => navigate(GOTO_PATHS["goto:prayers"]),
  });

  const { title, subtitle } = titleFor(pathname);

  return (
    <>
      <OfflineBanner />
      {mode === "desktop" ? (
        <DesktopShell
          title={title}
          subtitle={subtitle}
          pathname={pathname}
          railCollapsed={railCollapsed}
        >
          {children}
        </DesktopShell>
      ) : (
        <MobileShell title={title} subtitle={subtitle} pathname={pathname}>
          {children}
        </MobileShell>
      )}
      <ShortcutsHelp open={helpOpen} onOpenChange={setHelpOpen} />
    </>
  );
}
