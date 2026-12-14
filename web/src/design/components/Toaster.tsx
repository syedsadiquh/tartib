"use client";

import { Toaster as SonnerToaster } from "sonner";
import { useThemeMode } from "@/lib/theme";

/**
 * Toaster — sonner's viewport, themed from the same tokens as everything else.
 *
 * sonner renders outside the React tree's DOM position (a portal on body), so
 * it cannot inherit a re-themed subtree; it has to be told which theme to draw.
 * That is why this wrapper exists instead of mounting `<Toaster />` directly in
 * the layout.
 */
export function Toaster() {
  const { theme } = useThemeMode();

  return (
    <SonnerToaster
      theme={theme}
      position="bottom-right"
      closeButton
      toastOptions={{
        classNames: {
          toast: "rounded-card border border-hairline bg-surface-2 text-ink shadow-soft",
          description: "text-muted",
          actionButton: "bg-primary text-on-primary rounded-control",
          cancelButton: "bg-surface-3 text-ink rounded-control",
        },
      }}
    />
  );
}
