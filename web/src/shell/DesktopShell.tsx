"use client";

import { useState, type ReactNode } from "react";
import { Header } from "./Header";
import { Rail } from "./Rail";
import { ShellSlotsProvider } from "./ShellSlots";

/**
 * Desktop shell (WEB-03 §3.2, plan 07 §3.2): the three columns every frame
 * uses — rail, main column, context panel.
 *
 * The main column owns its page header and its own scroll area, so content
 * scrolls under a fixed header. The context panel starts level with the header
 * and runs the full height beside it; it is `empty:hidden` so a screen that
 * needs no context panel gets the full width back.
 *
 * Widths come from the frames: rail 220, gutter 16, context panel 340. (The
 * Today frame is drawn at 240/320; every other screen frame is 220/340 and the
 * plan has said 220 since WEB-03, so the odd one out is that frame's drift.)
 */
export function DesktopShell({
  title,
  pathname,
  railCollapsed,
  children,
}: {
  title: string;
  pathname: string;
  railCollapsed: boolean;
  children: ReactNode;
}) {
  const [headerSlot, setHeaderSlot] = useState<HTMLElement | null>(null);
  const [asideSlot, setAsideSlot] = useState<HTMLElement | null>(null);

  return (
    <ShellSlotsProvider header={headerSlot} aside={asideSlot}>
      <div data-testid="desktop-shell" className="flex h-dvh w-full gap-4 overflow-hidden p-4">
        <Rail collapsed={railCollapsed} />
        <div className="flex min-w-0 flex-1 flex-col gap-4">
          <Header title={title} pathname={pathname} subtitleSlotRef={setHeaderSlot} />
          <main className="min-h-0 flex-1 overflow-y-auto">{children}</main>
        </div>
        {/* Full height of the shell, not content height: a context panel that
            grows past the viewport (the re-plan list) must scroll inside its
            own column instead of running off the bottom of the screen. */}
        <aside
          ref={setAsideSlot}
          aria-label="Context panel"
          className="h-full min-h-0 w-[340px] shrink-0 overflow-y-auto empty:hidden"
        />
      </div>
    </ShellSlotsProvider>
  );
}
