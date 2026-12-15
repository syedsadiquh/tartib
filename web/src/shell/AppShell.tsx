"use client";

import { usePathname } from "next/navigation";
import { useEffect, useState, useSyncExternalStore } from "react";
import type { ReactNode } from "react";
import { CaptureSheet } from "@/features/capture/CaptureSheet";
import { DesktopShell } from "./DesktopShell";
import { MobileShell } from "./MobileShell";
import { OfflineBanner } from "./OfflineBanner";
import { VersionMismatchBanner } from "./VersionSurfaces";
import { NAV_ITEMS } from "./nav";
import { ShortcutsHelp } from "./ShortcutsHelp";
import { Palette } from "./palette/Palette";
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

/**
 * `?palette=1` as a deep link (plan 07 §3.1).
 *
 * Read through `useSyncExternalStore` rather than `useSearchParams`: the latter
 * needs a Suspense boundary in every statically rendered page that hosts this
 * shell, and the flag only matters for the URL the app was opened at (plus
 * back/forward), which is exactly what `popstate` covers.
 */
const subscribePopState = (onChange: () => void) => {
  window.addEventListener("popstate", onChange);
  return () => window.removeEventListener("popstate", onChange);
};

const readPaletteFlag = () => new URLSearchParams(window.location.search).get("palette") === "1";

const readCaptureFlag = () => new URLSearchParams(window.location.search).get("capture") === "1";

function titleFor(pathname: string): string {
  const match = NAV_ITEMS.filter(
    (item) => pathname === item.href || pathname.startsWith(`${item.href}/`),
  ).sort((a, b) => b.href.length - a.href.length)[0];
  return match?.label ?? "Tartib";
}

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const mode = useBreakpoint();
  const railCollapsed = useRailCollapsed();
  const navigate = useNavigate();
  const [helpOpen, setHelpOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [flagDismissed, setFlagDismissed] = useState(false);
  const flagOpen = useSyncExternalStore(subscribePopState, readPaletteFlag, () => false);
  const [captureOpen, setCaptureOpen] = useState(false);
  const [captureSlot, setCaptureSlot] = useState<{ start: string; end: string } | null>(null);
  const captureFlag = useSyncExternalStore(subscribePopState, readCaptureFlag, () => false);

  // The tasks list's "+ New task", the palette's capture action and a picked
  // slot on the week grid dispatch this event; the shell owns the one capture
  // sheet instance. A slot rides along in `detail` (Notion-style click-to-add).
  useEffect(() => {
    const open = (event: Event) => {
      const detail = (event as CustomEvent).detail as { start?: string; end?: string } | undefined;
      setCaptureSlot(detail?.start && detail.end ? { start: detail.start, end: detail.end } : null);
      setCaptureOpen(true);
    };
    window.addEventListener("tartib:capture", open);
    return () => window.removeEventListener("tartib:capture", open);
  }, []);

  useShortcuts({
    palette: () => setPaletteOpen(true),
    capture: () => navigate(`${pathname}?capture=1`),
    review: () => navigate(`${pathname}?review=1`),
    help: () => setHelpOpen(true),
    "goto:today": () => navigate(GOTO_PATHS["goto:today"]),
    "goto:week": () => navigate(GOTO_PATHS["goto:week"]),
    "goto:tasks": () => navigate(GOTO_PATHS["goto:tasks"]),
    "goto:habits": () => navigate(GOTO_PATHS["goto:habits"]),
    "goto:prayers": () => navigate(GOTO_PATHS["goto:prayers"]),
  });

  const title = titleFor(pathname);

  return (
    <>
      <OfflineBanner />
      <VersionMismatchBanner />
      {mode === "desktop" ? (
        <DesktopShell title={title} pathname={pathname} railCollapsed={railCollapsed}>
          {children}
        </DesktopShell>
      ) : (
        <MobileShell title={title} pathname={pathname}>
          {children}
        </MobileShell>
      )}
      <CaptureSheet
        open={captureOpen || captureFlag}
        slot={captureSlot}
        onOpenChange={(open) => {
          setCaptureOpen(open);
          if (!open) {
            setCaptureSlot(null);
            if (captureFlag) navigate(pathname);
          }
        }}
      />
      <ShortcutsHelp open={helpOpen} onOpenChange={setHelpOpen} />
      <Palette
        open={paletteOpen || (flagOpen && !flagDismissed)}
        onOpenChange={(open) => {
          setPaletteOpen(open);
          if (open) return;
          // Closing a deep-linked palette drops the flag, so a refresh does not
          // reopen it.
          if (flagOpen) {
            setFlagDismissed(true);
            navigate(pathname);
          }
        }}
      />
    </>
  );
}
