"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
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

/**
 * Patch one settings section (WEB-20's auto-apply toggle writes
 * `block_rules.auto_apply_safe` this way). The section version rides along
 * from `meta.<section>.version` so a stale write is a 409, never a silent
 * overwrite; `data` is the full merged section, the API's contract.
 */
export function usePatchSettingsSection() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (input: {
      section: string;
      data: Record<string, unknown>;
      version: number;
    }) =>
      unwrap(
        await api.PATCH("/api/v1/settings/{section}", {
          params: { path: { section: input.section } },
          body: { data: input.data, version: input.version },
        }),
        `PATCH /settings/${input.section}`,
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: qk.settings() }),
  });
}

/** One section's values + version out of the settings map, narrowed once. */
export function readSection(
  settings: Record<string, unknown> | undefined,
  section: string,
): { data: Record<string, unknown>; version: number } {
  const data = (settings?.[section] as Record<string, unknown> | undefined) ?? {};
  const meta = settings?.["meta"] as Record<string, { version?: unknown }> | undefined;
  const version = meta?.[section]?.["version"];
  return { data, version: typeof version === "number" ? version : 0 };
}

/** Preview a precedence order without saving (WEB-24b): warnings + this-week summary. */
export function usePrecedencePreview() {
  return useMutation({
    mutationFn: async (order: string[]) =>
      unwrap(
        await api.POST("/api/v1/settings/precedence/preview", { body: { order } }),
        "POST /settings/precedence/preview",
      ),
  });
}

/** Reset one section to its seeded defaults (SET-15, confirmed by the caller). */
export function useResetSettingsSection() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (section: string) =>
      unwrap(
        await api.POST("/api/v1/settings/{section}/reset", {
          params: { path: { section } },
          body: { confirm: true },
        }),
        `POST /settings/${section}/reset`,
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: qk.settings() }),
  });
}
