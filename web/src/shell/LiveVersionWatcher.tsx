"use client";

import { useLiveVersion } from "@/api/hooks/useLiveVersion";

/**
 * Mounts the live-version poll once for the signed-in app (WEB-28).
 *
 * It renders nothing: the hook's whole job is to notice a `data_version` change
 * and invalidate what the change affects. It sits inside `QueryClientProvider`
 * but outside the shell's children, so it survives navigation between screens
 * and polls once rather than once per route.
 */
export function LiveVersionWatcher() {
  useLiveVersion();
  return null;
}
