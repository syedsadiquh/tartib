"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "../client";
import { qk } from "../keys";
import { unwrap } from "../result";

/**
 * Query hooks (WEB-04). One file per feature, each a thin wrapper: the shape of
 * the data is the generated schema's, not a hand-written copy, so a backend
 * field rename fails the build instead of rendering `undefined`.
 *
 * Every query is read-only. Mutations live beside their feature's hook and own
 * the optimistic update and the undo toast.
 */

/** The signed-in user and the bootstrap the shell needs. */
export function useMe() {
  return useQuery({
    queryKey: qk.me(),
    queryFn: async () => unwrap(await api.GET("/api/v1/auth/me"), "GET /auth/me"),
  });
}

export function useSettings() {
  return useQuery({
    queryKey: qk.settings(),
    queryFn: async () => unwrap(await api.GET("/api/v1/settings"), "GET /settings"),
    // Settings change rarely and every screen depends on them; a stale time of
    // a minute would mean a timezone edit takes a minute to show anywhere.
    staleTime: 60_000,
  });
}

/**
 * The settings timezone, with the device's zone as a last resort.
 *
 * `SettingsOut` is a map of sections, and the generated schema types each one as
 * `unknown` because sections are data-driven (`meta` + `json_schema` describe
 * them). This is the one place that narrowing happens, so no screen has to write
 * a cast of its own.
 *
 * Screens should not have to handle `undefined`: before the settings load,
 * rendering in the device zone is what a person expects anyway, and the settings
 * value replaces it on the next render.
 */
export function readTimezone(settings: Record<string, unknown> | undefined): string | undefined {
  const general = settings?.["general"] as { timezone?: unknown } | undefined;
  return typeof general?.timezone === "string" ? general.timezone : undefined;
}

/**
 * The week's first day (1 = Monday), from settings.
 *
 * It is a setting rather than a constant for the same reason the slot length is:
 * a hard-coded week start is a scheduling number (SET-0), and the week grid
 * (WEB-11) has to agree with the engine about where a week begins.
 */
export function readWeekStartsOn(settings: Record<string, unknown> | undefined): number {
  const general = settings?.["general"] as { week_starts_on?: unknown } | undefined;
  return typeof general?.week_starts_on === "number" ? general.week_starts_on : 1;
}

export function useWeekStartsOn(): number {
  const { data } = useSettings();
  return readWeekStartsOn(data);
}

export function useTimezone(): string {
  const { data } = useSettings();
  return readTimezone(data) ?? Intl.DateTimeFormat().resolvedOptions().timeZone;
}
