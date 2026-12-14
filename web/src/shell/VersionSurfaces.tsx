"use client";

import { useHealth } from "@/api/hooks/useHealth";

/**
 * Version surfaces (F-07).
 *
 * Two rules from the versioning plan, in one place:
 * - the footer names both versions, so "which deploy am I looking at" has an
 *   answer without shelling into a server;
 * - a **major.minor** mismatch means a half-rolled-out deploy (a Vercel build
 *   ahead of the VPS, or the reverse) and gets a small banner. Patch differences
 *   do not: they change behaviour only in ways the API does not, and a banner
 *   that fires on every patch is one people learn to ignore.
 */

/** `0.8.1` → `0.8`. Non-semver input (a `dev` build) returns itself. */
export function majorMinor(version: string | undefined | null): string | null {
  if (!version) return null;
  const match = /^(\d+)\.(\d+)/.exec(version);
  return match ? `${match[1]}.${match[2]}` : version;
}

/**
 * The web's own version, inlined at build time from `package.json`.
 *
 * A function rather than a constant so a test can stub the environment; Next
 * still inlines the `process.env.NEXT_PUBLIC_APP_VERSION` expression itself.
 */
export function webVersion(): string {
  return process.env.NEXT_PUBLIC_APP_VERSION ?? "dev";
}

export function useVersionMismatch(): boolean {
  const { data } = useHealth();
  const api = majorMinor(data?.app_version);
  const web = majorMinor(webVersion());
  if (!api || !web) return false;
  return api !== web;
}

export function VersionMismatchBanner() {
  const mismatch = useVersionMismatch();
  if (!mismatch) return null;

  return (
    <div
      role="status"
      data-testid="version-mismatch"
      className="border-b border-hairline bg-flag-bg px-4 py-1.5 text-center text-label-sm text-flag"
    >
      Update in progress — reload soon
    </div>
  );
}

export function VersionFooter() {
  const { data } = useHealth();
  const api = data?.app_version ?? "…";

  return (
    <p data-testid="version-footer" className="font-mono text-mono-sm text-faint">
      Tartib v{webVersion()} · API v{api}
    </p>
  );
}
