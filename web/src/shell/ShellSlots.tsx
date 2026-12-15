"use client";

import { createContext, useContext, type ReactNode } from "react";
import { createPortal } from "react-dom";

/**
 * Slots the desktop shell exposes to a screen (plan 07 §3.2).
 *
 * Every frame in the design file is a three-column layout: the rail, the main
 * column (page header over its own scroll area) and a full-height context
 * panel that starts level with the header, not below it. The header and the
 * panel are the shell's structure, but their *content* is per-screen data —
 * today's date and remaining time, this week's flagged card, the payments
 * rule card. So the shell renders two empty target boxes and screens portal
 * into them.
 *
 * With no desktop shell above it (mobile, a test, a print view) both slots
 * render their children in place instead of dropping them — a screen can use
 * them without knowing which shell it is in.
 */
type ShellSlotsValue = {
  header: HTMLElement | null;
  aside: HTMLElement | null;
};

const ShellSlotsContext = createContext<ShellSlotsValue | null>(null);

export function ShellSlotsProvider({
  header,
  aside,
  children,
}: {
  header: HTMLElement | null;
  aside: HTMLElement | null;
  children: ReactNode;
}) {
  return (
    <ShellSlotsContext.Provider value={{ header, aside }}>{children}</ShellSlotsContext.Provider>
  );
}

/** The line under the page title: the date and what the day still holds. */
export function ShellHeaderSubtitle({ children }: { children: ReactNode }) {
  const slots = useContext(ShellSlotsContext);
  if (!slots?.header) return <p className="font-mono text-mono-md text-muted">{children}</p>;
  return createPortal(
    <p className="font-mono text-mono-md text-muted">{children}</p>,
    slots.header,
  );
}

/** The right context column. On narrow screens it renders in flow instead. */
export function ShellAside({ children, label }: { children: ReactNode; label?: string }) {
  const slots = useContext(ShellSlotsContext);
  const body = (
    <div aria-label={label} className="flex h-full min-h-0 flex-col gap-4">
      {children}
    </div>
  );
  if (!slots?.aside) return body;
  return createPortal(body, slots.aside);
}
