"use client";

import type { ReactNode } from "react";
import { Header } from "./Header";
import { Rail } from "./Rail";

/**
 * Desktop shell (WEB-03 §3.2): rail, header, scrolling main column.
 *
 * The context panel the diagram shows on the right is per-screen and arrives
 * with the screens that need one, so there is no third column here yet.
 */
export function DesktopShell({
  title,
  subtitle,
  pathname,
  railCollapsed,
  children,
}: {
  title: string;
  subtitle?: string;
  pathname: string;
  railCollapsed: boolean;
  children: ReactNode;
}) {
  return (
    <div data-testid="desktop-shell" className="flex h-dvh w-full gap-4 overflow-hidden p-4">
      <Rail collapsed={railCollapsed} />
      <div className="flex min-w-0 flex-1 flex-col gap-4">
        <Header title={title} subtitle={subtitle} pathname={pathname} />
        <main className="min-h-0 flex-1 overflow-y-auto">{children}</main>
      </div>
    </div>
  );
}
