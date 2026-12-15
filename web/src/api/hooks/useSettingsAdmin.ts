"use client";

import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../client";
import { qk } from "../keys";
import { unwrap } from "../result";
import { useRefreshSchedule } from "./useUndo";
import type { components } from "../schema";

/**
 * Settings-admin hooks (WEB-24 slice C): calendars + routing, Google
 * connection, write-only secrets, vocabularies, passkeys/sessions,
 * profile rename, audit log, settings export/import. Reads are thin
 * wrappers over the generated schema; writes invalidate what they touch.
 */
const adminKey = (part: string) => [...qk.all, "settings-admin", part] as const;

export type Calendar = components["schemas"]["CalendarOut"];
export type RoutingRow = components["schemas"]["RoutingRowOut"];
export type VocabItem = components["schemas"]["VocabItemOut"];
export type VocabKind = VocabItem["kind"];

export function useRoutingTable() {
  return useQuery({
    queryKey: adminKey("routing"),
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/calendars/routing"), "GET /calendars/routing"),
  });
}

export function usePatchCalendar() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (input: {
      calendarId: string;
      body: components["schemas"]["CalendarPatchIn"];
    }) =>
      unwrap(
        await api.PATCH("/api/v1/calendars/{calendar_id}", {
          params: { path: { calendar_id: input.calendarId } },
          body: input.body,
        }),
        "PATCH /calendars/{id}",
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: [...qk.all, "calendars"] }),
  });
}

export function useDiscoverCalendars() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () =>
      unwrap(await api.POST("/api/v1/calendars/discover", {}), "POST /calendars/discover"),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: [...qk.all, "calendars"] });
      void queryClient.invalidateQueries({ queryKey: adminKey("routing") });
    },
  });
}

export function useGoogleStatus() {
  return useQuery({
    queryKey: adminKey("google-status"),
    queryFn: async () => unwrap(await api.GET("/api/v1/google/status"), "GET /google/status"),
  });
}

export function useGoogleConnectUrl() {
  return useMutation({
    mutationFn: async () =>
      unwrap(await api.POST("/api/v1/google/connect", {}), "POST /google/connect"),
  });
}

export function useGoogleDisconnect() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () =>
      unwrap(
        await api.POST("/api/v1/google/disconnect", { body: { confirm: true } }),
        "POST /google/disconnect",
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: adminKey("google-status") });
      void queryClient.invalidateQueries({ queryKey: qk.me() });
    },
  });
}

export function useSecretStatuses() {
  return useQuery({
    queryKey: adminKey("secrets"),
    queryFn: async () => unwrap(await api.GET("/api/v1/settings/secrets"), "GET /settings/secrets"),
  });
}

export function usePutSecret() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (input: { name: string; value: string }) =>
      unwrap(
        await api.PUT("/api/v1/settings/secrets/{name}", {
          params: { path: { name: input.name } },
          body: { value: input.value },
        }),
        `PUT /settings/secrets/${input.name}`,
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: adminKey("secrets") }),
  });
}

export function useVocab(kind: VocabKind) {
  return useQuery({
    queryKey: adminKey(`vocab-${kind}`),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/vocab/{kind}", { params: { path: { kind } } }),
        "GET /vocab/{kind}",
      ),
  });
}

function useVocabInvalidate(kind: VocabKind) {
  const queryClient = useQueryClient();
  return () => {
    void queryClient.invalidateQueries({ queryKey: adminKey(`vocab-${kind}`) });
    void queryClient.invalidateQueries({ queryKey: qk.settings() });
    void queryClient.invalidateQueries({ queryKey: adminKey("routing") });
  };
}

export function useCreateVocab(kind: VocabKind) {
  const invalidate = useVocabInvalidate(kind);
  return useMutation({
    mutationFn: async (body: components["schemas"]["VocabCreateIn"]) =>
      unwrap(
        await api.POST("/api/v1/vocab/{kind}", { params: { path: { kind } }, body }),
        "POST /vocab/{kind}",
      ),
    onSuccess: invalidate,
  });
}

export function usePatchVocab(kind: VocabKind) {
  const invalidate = useVocabInvalidate(kind);
  return useMutation({
    mutationFn: async (input: { itemId: string; body: components["schemas"]["VocabPatchIn"] }) =>
      unwrap(
        await api.PATCH("/api/v1/vocab/{kind}/{item_id}", {
          params: { path: { kind, item_id: input.itemId } },
          body: input.body,
        }),
        "PATCH /vocab/{kind}/{id}",
      ),
    onSuccess: invalidate,
  });
}

export function useDeleteVocab(kind: VocabKind) {
  const invalidate = useVocabInvalidate(kind);
  return useMutation({
    mutationFn: async (input: { itemId: string; disable: boolean }) =>
      unwrap(
        await api.DELETE("/api/v1/vocab/{kind}/{item_id}", {
          params: { path: { kind, item_id: input.itemId }, query: { disable: input.disable } },
        }),
        "DELETE /vocab/{kind}/{id}",
      ),
    onSuccess: invalidate,
  });
}

export function useReorderVocab(kind: VocabKind) {
  const invalidate = useVocabInvalidate(kind);
  return useMutation({
    mutationFn: async (ids: string[]) =>
      unwrap(
        await api.POST("/api/v1/vocab/{kind}/reorder", {
          params: { path: { kind } },
          body: { ids },
        }),
        "POST /vocab/{kind}/reorder",
      ),
    onSuccess: invalidate,
  });
}

export function usePasskeys() {
  return useQuery({
    queryKey: adminKey("passkeys"),
    queryFn: async () => unwrap(await api.GET("/api/v1/auth/passkeys"), "GET /auth/passkeys"),
  });
}

export function useDeletePasskey() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (passkeyId: string) =>
      unwrap(
        await api.DELETE("/api/v1/auth/passkeys/{passkey_id}", {
          params: { path: { passkey_id: passkeyId } },
        }),
        "DELETE /auth/passkeys/{id}",
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: adminKey("passkeys") });
      void queryClient.invalidateQueries({ queryKey: qk.me() });
    },
  });
}

export function useSessions() {
  return useQuery({
    queryKey: adminKey("sessions"),
    queryFn: async () => unwrap(await api.GET("/api/v1/auth/sessions"), "GET /auth/sessions"),
  });
}

export function useRevokeSession() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (sessionId: string) =>
      unwrap(
        await api.DELETE("/api/v1/auth/sessions/{session_id}", {
          params: { path: { session_id: sessionId } },
        }),
        "DELETE /auth/sessions/{id}",
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: adminKey("sessions") }),
  });
}

export function useRenameOwner() {
  const queryClient = useQueryClient();
  const refresh = useRefreshSchedule();
  return useMutation({
    mutationFn: async (displayName: string) =>
      unwrap(
        await api.PATCH("/api/v1/auth/me", { body: { display_name: displayName } }),
        "PATCH /auth/me",
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: qk.me() });
      refresh();
    },
  });
}

export function useAuditLog() {
  return useInfiniteQuery({
    queryKey: adminKey("audit"),
    initialPageParam: undefined as string | undefined,
    queryFn: async ({ pageParam }) =>
      unwrap(
        await api.GET("/api/v1/audit", { params: { query: { cursor: pageParam, limit: 50 } } }),
        "GET /audit",
      ),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
}

export function useExportSettings() {
  return useMutation({
    mutationFn: async () =>
      unwrap(await api.GET("/api/v1/settings/export"), "GET /settings/export"),
  });
}

export function useImportSettings() {
  const refresh = useRefreshSchedule();
  return useMutation({
    mutationFn: async (input: { document: Record<string, unknown>; dryRun: boolean }) =>
      unwrap(
        await api.POST("/api/v1/settings/import", {
          body: { document: input.document, dry_run: input.dryRun },
        }),
        "POST /settings/import",
      ),
    onSuccess: (_data, input) => {
      if (!input.dryRun) refresh([qk.settings()]);
    },
  });
}
