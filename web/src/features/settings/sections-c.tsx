"use client";

import { useRef, useState } from "react";
import { ChevronDown, ChevronUp, Trash2 } from "lucide-react";
import { Button, ConfirmDialog, Skeleton, formatTime } from "@/design/components";
import {
  useAuditLog,
  useCreateVocab,
  useDeletePasskey,
  useDeleteVocab,
  useDiscoverCalendars,
  useExportSettings,
  useGoogleConnectUrl,
  useGoogleDisconnect,
  useGoogleStatus,
  useImportSettings,
  usePasskeys,
  usePatchCalendar,
  usePatchVocab,
  usePutSecret,
  useRenameOwner,
  useReorderVocab,
  useRevokeSession,
  useRoutingTable,
  useSecretStatuses,
  useSessions,
  useVocab,
  type VocabItem,
  type VocabKind,
} from "@/api/hooks/useSettingsAdmin";
import { useCalendars } from "@/api/hooks/useCapture";
import { useMe, useTimezone } from "@/api/hooks/useMe";
import { deviceName, passkeysSupported, registerPasskey } from "@/lib/passkey";
import { fmtDay } from "@/lib/time";
import {
  Banner,
  FieldGrid,
  NumberField,
  SectionShell,
  SelectField,
  SwitchField,
  TextField,
  TimeField,
} from "./fields";
import type { SectionProps } from "./sections-a";

const FIELD_CLASS =
  "h-9 w-full rounded-control border border-hairline bg-surface-2 px-2 text-body-sm text-ink";

function num(data: Record<string, unknown>, key: string, fallback = 0): number {
  const v = data[key];
  return typeof v === "number" ? v : fallback;
}
function str(data: Record<string, unknown>, key: string): string {
  const v = data[key];
  return typeof v === "string" ? v : "";
}

/** Write-only secret field: status chip + password input + Save. Values never render back. */
export function SecretField({ name, label }: { name: string; label: string }) {
  const statuses = useSecretStatuses();
  const put = usePutSecret();
  const [value, setValue] = useState("");
  const status = (Array.isArray(statuses.data) ? statuses.data : []).find((s) => s.name === name);
  return (
    <div className="flex flex-col gap-1">
      <span className="text-label-sm font-semibold tracking-[0.6px] text-muted uppercase">
        {label}{" "}
        <span className="font-normal normal-case">
          {status ? (status.is_set ? `· set (${status.source})` : "· not set") : ""}
        </span>
      </span>
      <div className="flex gap-2">
        <input
          aria-label={`${label} value`}
          type="password"
          autoComplete="off"
          className={FIELD_CLASS}
          value={value}
          placeholder="Write-only — saved value is never shown"
          onChange={(e) => setValue(e.target.value)}
        />
        <Button
          size="sm"
          variant="secondary"
          disabled={!value || put.isPending}
          onClick={() => put.mutate({ name, value }, { onSuccess: () => setValue("") })}
        >
          Save
        </Button>
      </div>
      {put.isError ? (
        <span className="text-label-sm text-danger">Could not save that secret.</span>
      ) : null}
    </div>
  );
}

/** Google account (WEB-24c, SET-1): connection card + re-authorize/disconnect + redirect URI + client secrets. */
export function GoogleAccountSection({ data, save }: SectionProps) {
  const timeZone = useTimezone();
  const status = useGoogleStatus();
  const calendars = useCalendars();
  const connect = useGoogleConnectUrl();
  const disconnect = useGoogleDisconnect();
  const [confirming, setConfirming] = useState(false);
  const googleSection = data;
  const withPatch = (patch: Record<string, unknown>) =>
    save("google", { ...googleSection, ...patch });

  const reauthorize = () =>
    connect.mutate(undefined, {
      onSuccess: (result) => {
        const url = (result as { url?: string })?.url;
        if (url) window.location.href = url;
      },
    });

  return (
    <section aria-label="Google account" className="flex flex-col gap-4">
      <div>
        <h2 className="text-title-md font-semibold text-ink">Google account</h2>
        <p className="mt-0.5 text-body-sm text-muted">
          Calendar read/write through your Google account.
        </p>
      </div>
      {status.isLoading ? <Skeleton lines={4} /> : null}
      {status.data ? (
        <div className="rounded-card border border-hairline p-3">
          <p className="text-body-md font-medium text-ink">
            {status.data.connected ? (status.data.email ?? "Connected") : "Not connected"}{" "}
            <span className="text-label-sm font-semibold tracking-[0.6px] text-muted uppercase">
              {status.data.status ?? "never connected"}
            </span>
          </p>
          <p className="mt-1 text-body-sm text-muted">
            Calendar read/write · {Array.isArray(calendars.data) ? calendars.data.length : 0}{" "}
            calendars found
          </p>
          {status.data.token_expires_at ? (
            <p className="text-body-sm text-muted tabular-nums">
              Token expires {fmtDay(status.data.token_expires_at, timeZone)}{" "}
              {formatTime(status.data.token_expires_at, timeZone)}
            </p>
          ) : null}
          {status.data.last_error ? (
            <p className="text-body-sm text-danger">Last error: {status.data.last_error}</p>
          ) : null}
          {status.data.scopes?.length ? (
            <p className="mt-1 text-label-sm text-muted">
              Granted scopes: {status.data.scopes.join(" · ")}
            </p>
          ) : null}
          <div className="mt-3 flex flex-wrap gap-2">
            <Button
              size="sm"
              variant="secondary"
              disabled={connect.isPending}
              onClick={reauthorize}
            >
              {status.data.connected ? "Re-authorize" : "Connect Google"}
            </Button>
            {status.data.connected ? (
              <Button
                size="sm"
                variant="ghost"
                disabled={disconnect.isPending}
                onClick={() => setConfirming(true)}
              >
                Disconnect
              </Button>
            ) : null}
          </div>
          {connect.isError ? (
            <p className="mt-2 text-body-sm text-danger">
              Could not start Google sign-in — check the client id/secret below.
            </p>
          ) : null}
        </div>
      ) : null}
      <FieldGrid>
        <TextField
          label="Redirect URI (self-hosting)"
          value={
            typeof googleSection["redirect_uri"] === "string" ? googleSection["redirect_uri"] : ""
          }
          hint={
            status.data?.redirect_uri
              ? `Currently resolved: ${status.data.redirect_uri}`
              : "Leave empty to use the app base URL."
          }
          onSave={(v) => withPatch({ redirect_uri: v || null })}
        />
        <NumberField
          label="Sync interval (minutes)"
          value={num(googleSection, "sync_interval_min")}
          min={1}
          onSave={(v) => withPatch({ sync_interval_min: v })}
        />
      </FieldGrid>
      <FieldGrid>
        <SecretField name="google_client_id" label="Google client ID" />
        <SecretField name="google_client_secret" label="Google client secret" />
      </FieldGrid>
      <ConfirmDialog
        open={confirming}
        onOpenChange={setConfirming}
        title="Disconnect Google?"
        consequence="Tartib stops reading and writing your calendars until you reconnect. Existing calendar events are not deleted."
        confirmLabel="Disconnect"
        loading={disconnect.isPending}
        onConfirm={() => disconnect.mutate(undefined, { onSuccess: () => setConfirming(false) })}
      />
    </section>
  );
}

/** Calendars (WEB-24c, SET-2..4): discovered table + routing defaults. */
export function CalendarsSection({ data, save }: SectionProps) {
  const calendars = useCalendars();
  const routing = useRoutingTable();
  const patchCalendar = usePatchCalendar();
  const discover = useDiscoverCalendars();
  const subjects = useVocab("subject");
  const patchVocab = usePatchVocab("subject");
  const sectionData = (data["calendars"] as Record<string, unknown> | undefined) ?? {};
  const withPatch = (patch: Record<string, unknown>) =>
    save("calendars", { ...sectionData, ...patch });
  const calOptions = [
    { value: "", label: "— unrouted —" },
    ...(Array.isArray(calendars.data) ? calendars.data : []).map((c) => ({
      value: c.id,
      label: c.summary,
    })),
  ];

  const routeSave = (kind: string, key: string, calendarId: string | null) => {
    if (kind === "prayers") withPatch({ prayers_calendar_id: calendarId });
    else if (kind === "qada") withPatch({ qada_calendar_id: calendarId });
    else if (kind === "habits") withPatch({ habits_calendar_id: calendarId });
    else {
      const item = (subjects.data?.items ?? []).find((i) => i.key === key);
      if (item)
        patchVocab.mutate({
          itemId: item.id,
          body: { meta: { ...item.meta, calendar_id: calendarId } },
        });
    }
  };

  return (
    <SectionShell
      section="calendars"
      title="Calendars"
      intro="Which calendars feed meetings and may be written, and where each kind of block lands."
    >
      <div className="flex items-center justify-between">
        <h3 className="text-title-sm font-semibold text-ink">Discovered calendars</h3>
        <Button
          size="sm"
          variant="secondary"
          disabled={discover.isPending}
          onClick={() => discover.mutate()}
        >
          Discover again
        </Button>
      </div>
      {calendars.isLoading ? <Skeleton lines={4} /> : null}
      <div className="flex flex-col gap-2">
        {(Array.isArray(calendars.data) ? calendars.data : []).map((c) => (
          <div key={c.id} className="rounded-card border border-hairline px-3 py-2">
            <p className="flex items-center gap-2 text-body-md font-medium text-ink">
              <span
                aria-hidden
                className="size-3 rounded-full"
                style={{ backgroundColor: c.color }}
              />
              {c.summary}
              <span className="text-label-sm text-muted">{c.access_role}</span>
            </p>
            <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
              {(
                [
                  ["read_meetings", "Read meetings"],
                  ["writable", "Writable"],
                  ["treat_as_busy", "Busy"],
                  ["enabled", "Enabled"],
                ] as const
              ).map(([field, label]) => (
                <label key={field} className="flex items-center gap-1.5 text-body-sm text-ink">
                  <input
                    type="checkbox"
                    aria-label={`${c.summary} ${label}`}
                    checked={Boolean(c[field])}
                    onChange={(e) =>
                      patchCalendar.mutate({
                        calendarId: c.id,
                        body: { [field]: e.target.checked },
                      })
                    }
                  />
                  {label}
                </label>
              ))}
            </div>
          </div>
        ))}
        {!calendars.isLoading &&
        (Array.isArray(calendars.data) ? calendars.data.length : 0) === 0 ? (
          <p className="text-body-sm text-muted">
            No calendars yet — connect Google, then Discover again.
          </p>
        ) : null}
      </div>

      <div>
        <h3 className="text-title-sm font-semibold text-ink">Default calendar per subject</h3>
        <p className="text-body-sm text-muted">
          These are defaults, not gates — a task&apos;s own calendar always wins.
        </p>
        {routing.isLoading ? <Skeleton lines={3} className="mt-2" /> : null}
        <div className="mt-2 flex flex-col gap-1">
          {(routing.data ?? []).map((row) => (
            <label
              key={`${row.kind}-${row.key}`}
              className="flex items-center justify-between gap-2 text-body-sm"
            >
              <span className="text-ink">
                {row.label}
                {row.calendar_id == null ? <span className="text-muted"> · unrouted</span> : null}
              </span>
              <select
                aria-label={`Calendar for ${row.label}`}
                className="h-8 w-52 rounded-control border border-hairline bg-surface-2 px-2 text-body-sm text-ink"
                value={row.calendar_id ?? ""}
                onChange={(e) => routeSave(row.kind, row.key, e.target.value || null)}
              >
                {calOptions.map((o) => (
                  <option key={o.value || "none"} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
            </label>
          ))}
        </div>
      </div>

      <FieldGrid>
        <SelectField
          label="Fallback task calendar"
          value={
            typeof sectionData["fallback_task_calendar_id"] === "string"
              ? sectionData["fallback_task_calendar_id"]
              : ""
          }
          options={calOptions.filter((o) => o.value !== "")}
          allowEmpty
          onSave={(v) => withPatch({ fallback_task_calendar_id: v })}
        />
        <SwitchField
          label="All-day events count as busy"
          checked={sectionData["all_day_events_busy"] === true}
          onSave={(v) => withPatch({ all_day_events_busy: v })}
        />
      </FieldGrid>
    </SectionShell>
  );
}

const NOTIF_TYPES = [
  ["block_start", "Block start"],
  ["prayer", "Prayer"],
  ["plan_approval", "Plan approval"],
  ["overload", "Overload"],
] as const;

/** Notifications (WEB-24c, SET-11). */
export function NotificationsSection({ data, save }: SectionProps) {
  const section = "notifications";
  const withPatch = (patch: Record<string, unknown>) => save(section, { ...data, ...patch });
  const quiet = (data["quiet_hours"] as { start: string; end: string } | null | undefined) ?? null;
  const channels = (data["channels"] as string[] | undefined) ?? [];
  const channelOptions = [...new Set([...channels, "push", "email", "discord"])];

  return (
    <SectionShell
      section={section}
      title="Notifications"
      intro="What pings you, and how far ahead. Prayer pushes ignore quiet hours."
    >
      <div className="flex flex-col gap-2">
        {NOTIF_TYPES.map(([key, label]) => {
          const type = (data[key] as { enabled: boolean; lead_min: number } | undefined) ?? {
            enabled: true,
            lead_min: 0,
          };
          return (
            <div
              key={key}
              className="flex flex-wrap items-end gap-3 rounded-card border border-hairline px-3 py-2"
            >
              <SwitchField
                label={label}
                checked={type.enabled}
                onSave={(v) => withPatch({ [key]: { ...type, enabled: v } })}
              />
              <NumberField
                label="Lead (minutes)"
                value={type.lead_min}
                min={0}
                onSave={(v) => withPatch({ [key]: { ...type, lead_min: v } })}
              />
            </div>
          );
        })}
      </div>
      <FieldGrid>
        <TimeField
          label="Overload reminder time"
          value={str(data, "overload_reminder_time") || "08:00:00"}
          onSave={(v) => withPatch({ overload_reminder_time: v })}
        />
      </FieldGrid>
      <div className="rounded-card border border-hairline px-3 py-2">
        <SwitchField
          label="Quiet hours"
          description="Nothing but prayers pings inside this window."
          checked={quiet != null}
          onSave={(v) =>
            withPatch({ quiet_hours: v ? { start: "23:00:00", end: "07:00:00" } : null })
          }
        />
        {quiet ? (
          <div className="mt-2 flex flex-wrap gap-3">
            <TimeField
              label="Quiet from"
              value={quiet.start}
              onSave={(v) => withPatch({ quiet_hours: { ...quiet, start: v } })}
            />
            <TimeField
              label="Quiet until"
              value={quiet.end}
              onSave={(v) => withPatch({ quiet_hours: { ...quiet, end: v } })}
            />
          </div>
        ) : null}
      </div>
      <div>
        <h3 className="text-title-sm font-semibold text-ink">Channels</h3>
        <div className="mt-1 flex flex-wrap gap-3">
          {channelOptions.map((channel) => (
            <label key={channel} className="flex items-center gap-1.5 text-body-sm text-ink">
              <input
                type="checkbox"
                aria-label={`Channel ${channel}`}
                checked={channels.includes(channel)}
                onChange={(e) =>
                  withPatch({
                    channels: e.target.checked
                      ? [...channels, channel]
                      : channels.filter((c) => c !== channel),
                  })
                }
              />
              {channel}
            </label>
          ))}
        </div>
        {(data["channels"] as string[] | undefined)?.includes("push") ? (
          <p className="mt-2 text-body-sm text-muted">
            Device subscription arrives with WEB-26 (push) — the channel toggle above is its switch.
          </p>
        ) : null}
      </div>
    </SectionShell>
  );
}

/** Backup & restore (WEB-24c, SET-12/16): form + settings export/import dry-run. Mirror execution is IN-08. */
export function BackupSection({ data, save }: SectionProps) {
  const section = "backup";
  const withPatch = (patch: Record<string, unknown>) => save(section, { ...data, ...patch });
  const exportSettings = useExportSettings();
  const importSettings = useImportSettings();
  const [importSummary, setImportSummary] = useState<string | null>(null);
  const [pendingDoc, setPendingDoc] = useState<Record<string, unknown> | null>(null);
  const [confirming, setConfirming] = useState(false);
  const fileRef = useRef<HTMLInputElement | null>(null);
  const notionIds = (data["notion_ids"] as Record<string, string> | undefined) ?? {};

  const downloadExport = () =>
    exportSettings.mutate(undefined, {
      onSuccess: (doc) => {
        const blob = new Blob([JSON.stringify(doc, null, 2)], { type: "application/json" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = "tartib-settings.json";
        a.click();
        URL.revokeObjectURL(url);
      },
    });

  const onFile = (file: File | undefined) => {
    if (!file) return;
    void file.text().then((text) => {
      try {
        const doc = JSON.parse(text) as Record<string, unknown>;
        setPendingDoc(doc);
        importSettings.mutate(
          { document: doc, dryRun: true },
          {
            onSuccess: (result) =>
              setImportSummary(
                `Dry run: ${Object.keys(result.sections).length} sections, vocab ${JSON.stringify(result.vocab)} — nothing changed yet.`,
              ),
          },
        );
      } catch {
        setImportSummary("That file is not valid JSON.");
      }
    });
  };

  return (
    <SectionShell
      section={section}
      title="Backup & restore"
      intro="Notion mirror settings and settings export/import. Mirror execution lands with IN-08."
    >
      <FieldGrid>
        <SwitchField
          label="Mirror to Notion"
          checked={data["notion_enabled"] === true}
          onSave={(v) => withPatch({ notion_enabled: v })}
        />
        <TextField
          label="Notion parent page ID"
          value={str(data, "notion_parent_page_id")}
          onSave={(v) => withPatch({ notion_parent_page_id: v || null })}
        />
        <SelectField
          label="Mirror frequency"
          value={str(data, "mirror_frequency") || "daily"}
          options={[
            { value: "after_apply", label: "After every apply" },
            { value: "hourly", label: "Hourly" },
            { value: "daily", label: "Daily" },
          ]}
          onSave={(v) => withPatch({ mirror_frequency: v })}
        />
        <NumberField
          label="Retention (days)"
          value={num(data, "retention_days")}
          min={1}
          onSave={(v) => withPatch({ retention_days: v })}
        />
        <SwitchField
          label="pg_dump to Drive"
          checked={data["pg_dump_to_drive"] === true}
          onSave={(v) => withPatch({ pg_dump_to_drive: v })}
        />
      </FieldGrid>
      <SecretField name="notion_token" label="Notion token" />
      {Object.keys(notionIds).length ? (
        <p className="text-body-sm text-muted">
          Mirror databases:{" "}
          {Object.entries(notionIds)
            .map(([k, v]) => `${k} ${v}`)
            .join(" · ")}
        </p>
      ) : (
        <p className="text-body-sm text-muted">
          No mirror databases yet — IN-08 creates them on first mirror.
        </p>
      )}

      <div className="rounded-card border border-hairline p-3">
        <h3 className="text-title-sm font-semibold text-ink">Settings export / import</h3>
        <div className="mt-2 flex flex-wrap gap-2">
          <Button
            size="sm"
            variant="secondary"
            disabled={exportSettings.isPending}
            onClick={downloadExport}
          >
            Export settings JSON
          </Button>
          <Button size="sm" variant="secondary" onClick={() => fileRef.current?.click()}>
            Import settings JSON…
          </Button>
          <input
            ref={fileRef}
            type="file"
            accept="application/json"
            className="sr-only"
            aria-label="Import settings file"
            onChange={(e) => onFile(e.target.files?.[0])}
          />
          <Button
            size="sm"
            disabled={!pendingDoc || importSettings.isPending}
            onClick={() => setConfirming(true)}
          >
            Apply import
          </Button>
        </div>
        {importSummary ? (
          <p role="status" className="mt-2 text-body-sm text-muted">
            {importSummary}
          </p>
        ) : null}
        {importSettings.isError ? (
          <p role="alert" className="mt-2 text-body-sm text-danger">
            Import failed — nothing was changed.
          </p>
        ) : null}
      </div>
      <ConfirmDialog
        open={confirming}
        onOpenChange={setConfirming}
        title="Apply this settings import?"
        consequence="The imported sections replace the current ones (versions bumped). The dry-run summary above lists what will change."
        confirmLabel="Apply import"
        loading={importSettings.isPending}
        onConfirm={() =>
          pendingDoc &&
          importSettings.mutate(
            { document: pendingDoc, dryRun: false },
            {
              onSuccess: () => {
                setConfirming(false);
                setImportSummary("Import applied.");
                setPendingDoc(null);
              },
            },
          )
        }
      />
    </SectionShell>
  );
}

/** Monitoring (WEB-24c, NFR-3/4): grace/loud thresholds + webhook secrets. */
export function MonitoringSection({ data, save }: SectionProps) {
  const section = "monitoring";
  const withPatch = (patch: Record<string, unknown>) => save(section, { ...data, ...patch });
  return (
    <SectionShell
      section={section}
      title="Monitoring"
      intro="Dead-man's-switch thresholds for the hourly plan heartbeat."
    >
      <FieldGrid>
        <NumberField
          label="Grace minutes"
          value={num(data, "hourly_plan_grace_min")}
          min={0}
          onSave={(v) => withPatch({ hourly_plan_grace_min: v })}
        />
        <NumberField
          label="Loud after (consecutive misses)"
          value={num(data, "loud_after_consecutive_misses")}
          min={1}
          onSave={(v) => withPatch({ loud_after_consecutive_misses: v })}
        />
      </FieldGrid>
      <FieldGrid>
        <SecretField name="healthcheck_url" label="Healthchecks ping URL" />
        <SecretField name="discord_webhook" label="Discord alert webhook" />
      </FieldGrid>
      <Banner>
        Last heartbeat and hourly-run status arrive with the WK-05 watchdog — thresholds save now so
        the watchdog reads yours.
      </Banner>
    </SectionShell>
  );
}

/** Agent access defaults (WEB-24c): the token UI itself is WEB-25. */
export function AgentDefaultsSection({ data, save }: SectionProps) {
  const section = "agent";
  const withPatch = (patch: Record<string, unknown>) => save(section, { ...data, ...patch });
  return (
    <SectionShell
      section={section}
      title="Agent access"
      intro="Defaults stamped onto new agent tokens. Token management is WEB-25."
    >
      <FieldGrid>
        <NumberField
          label="Rate limit (requests/hour)"
          value={num(data, "default_rate_limit_per_hour")}
          min={1}
          onSave={(v) => withPatch({ default_rate_limit_per_hour: v })}
        />
        <NumberField
          label="Daily cap"
          value={num(data, "default_daily_cap")}
          min={1}
          onSave={(v) => withPatch({ default_daily_cap: v })}
        />
        <NumberField
          label="Bulk batch max"
          value={num(data, "default_batch_max")}
          min={1}
          onSave={(v) => withPatch({ default_batch_max: v })}
        />
      </FieldGrid>
    </SectionShell>
  );
}

/** Account & security (WEB-24c, SET-13): display name, passkeys, sessions. */
export function AccountSection({ data, save }: SectionProps) {
  void data;
  void save;
  const me = useMe();
  const rename = useRenameOwner();
  const passkeys = usePasskeys();
  const deletePasskey = useDeletePasskey();
  const sessions = useSessions();
  const revoke = useRevokeSession();
  const timeZone = useTimezone();
  const [adding, setAdding] = useState(false);
  const supported = typeof window !== "undefined" && passkeysSupported();

  const addPasskey = async () => {
    setAdding(true);
    try {
      await registerPasskey(deviceName());
    } catch {
      // Cancelled or unsupported — the list refresh below shows the truth.
    } finally {
      setAdding(false);
    }
  };

  return (
    <section aria-label="Account & security" className="flex flex-col gap-4">
      <div>
        <h2 className="text-title-md font-semibold text-ink">Account & security</h2>
        <p className="mt-0.5 text-body-sm text-muted">{me.data?.email ?? ""}</p>
      </div>
      <FieldGrid>
        <TextField
          label="Display name"
          value={me.data?.display_name ?? ""}
          onSave={(v) => v && rename.mutate(v)}
        />
      </FieldGrid>

      <div>
        <h3 className="text-title-sm font-semibold text-ink">Passkeys</h3>
        {passkeys.isLoading ? <Skeleton lines={2} className="mt-2" /> : null}
        <ul className="mt-2 flex flex-col gap-1">
          {(passkeys.data ?? []).map((pk) => (
            <li
              key={pk.id}
              className="flex items-center justify-between rounded-card border border-hairline px-3 py-2"
            >
              <span className="text-body-sm text-ink">
                {pk.name}
                <span className="text-muted">
                  {" "}
                  · added {fmtDay(pk.created_at, timeZone)}
                  {pk.last_used_at ? ` · last used ${fmtDay(pk.last_used_at, timeZone)}` : ""}
                </span>
              </span>
              <Button
                size="sm"
                variant="ghost"
                disabled={deletePasskey.isPending}
                onClick={() => deletePasskey.mutate(pk.id)}
              >
                Remove
              </Button>
            </li>
          ))}
        </ul>
        {supported ? (
          <Button
            size="sm"
            variant="secondary"
            className="mt-2"
            loading={adding}
            onClick={() => void addPasskey()}
          >
            Add a passkey to this device
          </Button>
        ) : (
          <p className="mt-2 text-body-sm text-muted">
            Passkeys are not supported in this browser.
          </p>
        )}
      </div>

      <div>
        <h3 className="text-title-sm font-semibold text-ink">Sessions</h3>
        {sessions.isLoading ? <Skeleton lines={2} className="mt-2" /> : null}
        <ul className="mt-2 flex flex-col gap-1">
          {(sessions.data ?? []).map((session) => (
            <li
              key={session.id}
              className="flex items-center justify-between rounded-card border border-hairline px-3 py-2"
            >
              <span className="text-body-sm text-ink tabular-nums">
                {fmtDay(session.created_at, timeZone)} → seen{" "}
                {fmtDay(session.last_seen_at, timeZone)}
              </span>
              <Button
                size="sm"
                variant="ghost"
                disabled={revoke.isPending}
                onClick={() => revoke.mutate(session.id)}
              >
                Revoke
              </Button>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

/** Audit log (WEB-24c, SET-14): cursor-paged table with before/after expand. */
export function AuditSection() {
  const audit = useAuditLog();
  const timeZone = useTimezone();
  const items = audit.data?.pages.flatMap((p) => p.items) ?? [];
  const [openId, setOpenId] = useState<number | null>(null);

  return (
    <section aria-label="Audit log" className="flex flex-col gap-3">
      <div>
        <h2 className="text-title-md font-semibold text-ink">Audit log</h2>
        <p className="mt-0.5 text-body-sm text-muted">
          Every recorded change, with before/after. Click a row for the diff.
        </p>
      </div>
      {audit.isLoading ? <Skeleton lines={6} /> : null}
      {audit.isError ? (
        <p role="alert" className="text-body-sm text-danger">
          Audit log could not be loaded.
        </p>
      ) : null}
      <ol className="flex flex-col">
        {items.map((entry) => (
          <li key={entry.id} className="border-b border-hairline py-2">
            <button
              type="button"
              className="block w-full text-left"
              aria-expanded={openId === entry.id}
              onClick={() => setOpenId(openId === entry.id ? null : entry.id)}
            >
              <span className="font-mono text-mono-sm text-muted tabular-nums">
                {formatTime(entry.ts, timeZone)}
              </span>{" "}
              <span className="text-body-sm font-medium text-ink">{entry.action}</span>{" "}
              <span className="text-body-sm text-muted">
                · {entry.actor} · {entry.area}
              </span>
            </button>
            {openId === entry.id ? (
              <div className="mt-1 grid grid-cols-1 gap-2 sm:grid-cols-2">
                <div>
                  <h4 className="text-label-sm font-semibold text-muted uppercase">Before</h4>
                  <pre className="mt-1 overflow-x-auto rounded-control bg-surface-2 p-2 text-label-lg text-ink">
                    {JSON.stringify(entry.before, null, 2) ?? "—"}
                  </pre>
                </div>
                <div>
                  <h4 className="text-label-sm font-semibold text-muted uppercase">After</h4>
                  <pre className="mt-1 overflow-x-auto rounded-control bg-surface-2 p-2 text-label-lg text-ink">
                    {JSON.stringify(entry.after, null, 2) ?? "—"}
                  </pre>
                </div>
              </div>
            ) : null}
          </li>
        ))}
      </ol>
      {audit.hasNextPage ? (
        <Button
          size="sm"
          variant="secondary"
          disabled={audit.isFetchingNextPage}
          onClick={() => void audit.fetchNextPage()}
        >
          Load more
        </Button>
      ) : null}
    </section>
  );
}

const VOCAB_TABS: { kind: VocabKind; label: string }[] = [
  { kind: "subject", label: "Subjects" },
  { kind: "priority", label: "Priorities" },
  { kind: "effort", label: "Effort" },
  { kind: "split_mode", label: "Split modes" },
];

/** Vocabularies (WEB-24c, SET-17): tabs per kind, rename, reorder, disable/delete, create, subject meta. */
export function VocabularySection() {
  const [kind, setKind] = useState<VocabKind>("subject");
  const list = useVocab(kind);
  const create = useCreateVocab(kind);
  const patch = usePatchVocab(kind);
  const remove = useDeleteVocab(kind);
  const reorder = useReorderVocab(kind);
  const calendars = useCalendars();
  const [failedId, setFailedId] = useState<string | null>(null);
  const [newKey, setNewKey] = useState("");
  const [newLabel, setNewLabel] = useState("");
  const [newKeywords, setNewKeywords] = useState("");
  const items = list.data?.items ?? [];
  const priorities = useVocab("priority");
  const efforts = useVocab("effort");

  const move = (index: number, dir: -1 | 1) => {
    const j = index + dir;
    if (j < 0 || j >= items.length) return;
    const ids = items.map((i) => i.id);
    [ids[index], ids[j]] = [ids[j]!, ids[index]!];
    reorder.mutate(ids);
  };

  const subjectMeta = (item: VocabItem, patchMeta: Record<string, unknown>) =>
    patch.mutate({ itemId: item.id, body: { meta: { ...item.meta, ...patchMeta } } });

  return (
    <section aria-label="Vocabularies" className="flex flex-col gap-3">
      <div>
        <h2 className="text-title-md font-semibold text-ink">Vocabularies</h2>
        <p className="mt-0.5 text-body-sm text-muted">
          The dropdown words everywhere else. Deleting an in-use item fails — disable it instead.
        </p>
      </div>
      <div className="flex flex-wrap gap-1" role="tablist" aria-label="Vocabulary kind">
        {VOCAB_TABS.map((tab) => (
          <button
            key={tab.kind}
            type="button"
            role="tab"
            aria-selected={kind === tab.kind}
            onClick={() => setKind(tab.kind)}
            className={
              kind === tab.kind
                ? "rounded-full bg-primary px-2.5 py-1 text-label-lg font-medium text-on-primary"
                : "rounded-full bg-surface-2 px-2.5 py-1 text-label-lg font-medium text-muted hover:text-ink"
            }
          >
            {tab.label}
          </button>
        ))}
      </div>

      {list.isLoading ? <Skeleton lines={5} /> : null}
      <ol className="flex flex-col gap-1">
        {items.map((item, index) => (
          <li key={item.id} className="rounded-card border border-hairline px-3 py-2">
            <div className="flex items-center gap-2">
              <span className="flex flex-col">
                <button
                  type="button"
                  aria-label={`Move ${item.label} up`}
                  onClick={() => move(index, -1)}
                  className="text-muted hover:text-ink"
                >
                  <ChevronUp aria-hidden className="size-4" />
                </button>
                <button
                  type="button"
                  aria-label={`Move ${item.label} down`}
                  onClick={() => move(index, 1)}
                  className="text-muted hover:text-ink"
                >
                  <ChevronDown aria-hidden className="size-4" />
                </button>
              </span>
              <input
                aria-label={`Label for ${item.key}`}
                className="h-8 w-44 rounded-control border border-hairline bg-surface-2 px-2 text-body-sm text-ink"
                defaultValue={item.label}
                key={item.label}
                onBlur={(e) => {
                  if (e.target.value && e.target.value !== item.label) {
                    patch.mutate({ itemId: item.id, body: { label: e.target.value } });
                  }
                }}
              />
              <span className="font-mono text-mono-sm text-muted">{item.key}</span>
              {!item.enabled ? (
                <span className="text-label-sm font-semibold text-warning uppercase">Disabled</span>
              ) : null}
              <span className="ml-auto flex gap-1">
                {item.enabled ? (
                  <Button
                    size="sm"
                    variant="ghost"
                    disabled={remove.isPending}
                    onClick={() =>
                      remove.mutate(
                        { itemId: item.id, disable: true },
                        { onError: () => setFailedId(item.id) },
                      )
                    }
                  >
                    Disable
                  </Button>
                ) : null}
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={remove.isPending}
                  onClick={() =>
                    remove.mutate(
                      { itemId: item.id, disable: false },
                      { onError: () => setFailedId(item.id), onSuccess: () => setFailedId(null) },
                    )
                  }
                >
                  <Trash2 aria-hidden className="mr-1 size-3.5" /> Delete
                </Button>
              </span>
            </div>
            {failedId === item.id ? (
              <p role="alert" className="mt-1 text-body-sm text-danger">
                This item is in use and cannot be deleted. Disable it instead — history keeps the
                key.
              </p>
            ) : null}
            {kind === "subject" ? (
              <div className="mt-2 flex flex-wrap items-end gap-3 pl-8">
                <label className="flex flex-col gap-1">
                  <span className="text-label-sm font-semibold tracking-[0.6px] text-muted uppercase">
                    Default calendar
                  </span>
                  <select
                    aria-label={`Default calendar for ${item.label}`}
                    className="h-8 rounded-control border border-hairline bg-surface-2 px-2 text-body-sm text-ink"
                    value={
                      typeof item.meta["calendar_id"] === "string" ? item.meta["calendar_id"] : ""
                    }
                    onChange={(e) => subjectMeta(item, { calendar_id: e.target.value || null })}
                  >
                    <option value="">—</option>
                    {(Array.isArray(calendars.data) ? calendars.data : []).map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.summary}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="flex flex-col gap-1">
                  <span className="text-label-sm font-semibold tracking-[0.6px] text-muted uppercase">
                    Default priority
                  </span>
                  <select
                    aria-label={`Default priority for ${item.label}`}
                    className="h-8 rounded-control border border-hairline bg-surface-2 px-2 text-body-sm text-ink"
                    value={
                      typeof item.meta["priority_key"] === "string" ? item.meta["priority_key"] : ""
                    }
                    onChange={(e) => subjectMeta(item, { priority_key: e.target.value || null })}
                  >
                    <option value="">—</option>
                    {(priorities.data?.items ?? []).map((p) => (
                      <option key={p.id} value={p.key}>
                        {p.label}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="flex flex-col gap-1">
                  <span className="text-label-sm font-semibold tracking-[0.6px] text-muted uppercase">
                    Default effort
                  </span>
                  <select
                    aria-label={`Default effort for ${item.label}`}
                    className="h-8 rounded-control border border-hairline bg-surface-2 px-2 text-body-sm text-ink"
                    value={
                      typeof item.meta["effort_key"] === "string" ? item.meta["effort_key"] : ""
                    }
                    onChange={(e) => subjectMeta(item, { effort_key: e.target.value || null })}
                  >
                    <option value="">—</option>
                    {(efforts.data?.items ?? []).map((p) => (
                      <option key={p.id} value={p.key}>
                        {p.label}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="flex flex-col gap-1">
                  <span className="text-label-sm font-semibold tracking-[0.6px] text-muted uppercase">
                    Keywords (comma)
                  </span>
                  <input
                    aria-label={`Keywords for ${item.label}`}
                    className="h-8 w-48 rounded-control border border-hairline bg-surface-2 px-2 text-body-sm text-ink"
                    defaultValue={((item.meta["keywords"] as string[] | undefined) ?? []).join(
                      ", ",
                    )}
                    key={((item.meta["keywords"] as string[] | undefined) ?? []).join(",")}
                    onBlur={(e) =>
                      subjectMeta(item, {
                        keywords: e.target.value
                          .split(",")
                          .map((s) => s.trim())
                          .filter(Boolean),
                      })
                    }
                  />
                </label>
              </div>
            ) : null}
            {kind === "split_mode" ? (
              <p className="mt-1 pl-8 text-body-sm text-muted">
                Behaviour: {String(item.meta["behaviour"] ?? "—")} (set at creation)
              </p>
            ) : null}
          </li>
        ))}
      </ol>

      <div className="rounded-card border border-hairline p-3">
        <h3 className="text-title-sm font-semibold text-ink">
          Add {VOCAB_TABS.find((t) => t.kind === kind)?.label}
        </h3>
        <div className="mt-2 flex flex-wrap items-end gap-2">
          <label className="flex flex-col gap-1">
            <span className="text-label-sm font-semibold tracking-[0.6px] text-muted uppercase">
              Key
            </span>
            <input
              aria-label="New item key"
              className="h-8 w-36 rounded-control border border-hairline bg-surface-2 px-2 text-body-sm text-ink"
              value={newKey}
              onChange={(e) => setNewKey(e.target.value)}
              placeholder="my_key"
            />
          </label>
          <label className="flex flex-col gap-1">
            <span className="text-label-sm font-semibold tracking-[0.6px] text-muted uppercase">
              Label
            </span>
            <input
              aria-label="New item label"
              className="h-8 w-44 rounded-control border border-hairline bg-surface-2 px-2 text-body-sm text-ink"
              value={newLabel}
              onChange={(e) => setNewLabel(e.target.value)}
              placeholder="My label"
            />
          </label>
          {kind === "subject" ? (
            <label className="flex flex-col gap-1">
              <span className="text-label-sm font-semibold tracking-[0.6px] text-muted uppercase">
                Keywords (comma)
              </span>
              <input
                aria-label="New item keywords"
                className="h-8 w-48 rounded-control border border-hairline bg-surface-2 px-2 text-body-sm text-ink"
                value={newKeywords}
                onChange={(e) => setNewKeywords(e.target.value)}
              />
            </label>
          ) : null}
          {kind === "split_mode" ? (
            <span className="text-body-sm text-muted">
              New split modes are created atomic; edit its meta server-side for subtasks/auto.
            </span>
          ) : null}
          <Button
            size="sm"
            disabled={!newKey.trim() || !newLabel.trim() || create.isPending}
            onClick={() =>
              create.mutate(
                {
                  key: newKey.trim(),
                  label: newLabel.trim(),
                  meta:
                    kind === "subject"
                      ? {
                          keywords: newKeywords
                            .split(",")
                            .map((s) => s.trim())
                            .filter(Boolean),
                        }
                      : kind === "split_mode"
                        ? { behaviour: "atomic" }
                        : undefined,
                },
                {
                  onSuccess: () => {
                    setNewKey("");
                    setNewLabel("");
                    setNewKeywords("");
                  },
                },
              )
            }
          >
            Add
          </Button>
        </div>
        {create.isError ? (
          <p role="alert" className="mt-2 text-body-sm text-danger">
            Could not add — the key may already exist.
          </p>
        ) : null}
      </div>
    </section>
  );
}
