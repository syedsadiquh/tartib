"use client";

import { useMemo, useState } from "react";
import { Check, Loader2 } from "lucide-react";
import { ErrorState, Skeleton } from "@/design/components";
import { readSection, usePatchSettingsSection, useSettings } from "@/api/hooks/useMe";
import { VersionFooter } from "@/shell/VersionSurfaces";
import { cn } from "@/lib/cn";
import {
  BlockRulesSection,
  GeneralSection,
  HabitDefaultsSection,
  TaskDefaultsSection,
  WorkingHoursSection,
  type SectionProps,
} from "./sections-a";
import { PrecedenceSection, PrayersSettingsSection } from "./sections-b";
import {
  AccountSection,
  AgentDefaultsSection,
  AuditSection,
  BackupSection,
  CalendarsSection,
  GoogleAccountSection,
  MonitoringSection,
  NotificationsSection,
  VocabularySection,
} from "./sections-c";

type SectionDef = {
  id: string;
  label: string;
  group: "Connections" | "Engine" | "System";
  render?: (props: SectionProps) => React.ReactNode;
};

const SECTIONS: SectionDef[] = [
  {
    id: "google",
    label: "Google account",
    group: "Connections",
    render: (p) => <GoogleAccountSection {...p} />,
  },
  {
    id: "precedence",
    label: "Precedence",
    group: "Connections",
    render: (p) => <PrecedenceSection {...p} />,
  },
  {
    id: "calendars",
    label: "Calendars",
    group: "Engine",
    render: (p) => <CalendarsSection {...p} />,
  },
  {
    id: "working_hours",
    label: "Working hours",
    group: "Engine",
    render: (p) => <WorkingHoursSection {...p} />,
  },
  {
    id: "block_rules",
    label: "Block rules",
    group: "Engine",
    render: (p) => <BlockRulesSection {...p} />,
  },
  {
    id: "prayers",
    label: "Prayers",
    group: "Engine",
    render: (p) => <PrayersSettingsSection {...p} />,
  },
  {
    id: "habit_defaults",
    label: "Habit defaults",
    group: "Engine",
    render: (p) => <HabitDefaultsSection {...p} />,
  },
  {
    id: "task_defaults",
    label: "Task defaults",
    group: "Engine",
    render: (p) => <TaskDefaultsSection {...p} />,
  },
  {
    id: "vocabulary",
    label: "Vocabularies",
    group: "Engine",
    render: () => <VocabularySection />,
  },
  { id: "general", label: "General", group: "Engine", render: (p) => <GeneralSection {...p} /> },
  {
    id: "notifications",
    label: "Notifications",
    group: "System",
    render: (p) => <NotificationsSection {...p} />,
  },
  {
    id: "monitoring",
    label: "Monitoring",
    group: "System",
    render: (p) => <MonitoringSection {...p} />,
  },
  {
    id: "backup",
    label: "Backup & restore",
    group: "System",
    render: (p) => <BackupSection {...p} />,
  },
  {
    id: "agent",
    label: "Agent access",
    group: "System",
    render: (p) => <AgentDefaultsSection {...p} />,
  },
  {
    id: "account",
    label: "Account & security",
    group: "System",
    render: (p) => <AccountSection {...p} />,
  },
  { id: "audit", label: "Audit log", group: "System", render: () => <AuditSection /> },
];

const GROUPS = ["Connections", "Engine", "System"] as const;

/**
 * Settings shell (WEB-24): grouped section nav, every field saving live
 * with its section version, and a header that always says whether the
 * last write landed. Sections land slice by slice on this shell.
 */
export function SettingsScreen() {
  const settings = useSettings();
  const patch = usePatchSettingsSection();
  const [selected, setSelected] = useState("general");
  const [hasSaved, setHasSaved] = useState(false);

  const vocab = useMemo(
    () =>
      Array.isArray(settings.data?.["vocabulary"])
        ? (settings.data["vocabulary"] as SectionProps["vocab"])
        : [],
    [settings.data],
  );

  const save = (section: string, data: Record<string, unknown>) => {
    const { version } = readSection(settings.data, section);
    patch.mutate(
      { section, data, version },
      {
        onSuccess: () => setHasSaved(true),
        onError: () => setHasSaved(false),
      },
    );
  };

  if (settings.isLoading) return <Skeleton lines={10} className="p-4" />;
  if (settings.isError || !settings.data) {
    return (
      <ErrorState
        title="Settings did not load"
        message="Your settings could not be read."
        onRetry={() => void settings.refetch()}
      />
    );
  }

  const active = SECTIONS.find((s) => s.id === selected) ?? SECTIONS[0]!;
  const activeData = readSection(settings.data, active.id).data;
  const slotGranularity = readSection(settings.data, "block_rules").data["slot_granularity_min"];
  const saveStatus = patch.isPending
    ? { icon: <Loader2 aria-hidden className="size-3.5 animate-spin" />, text: "Saving…" }
    : patch.isError
      ? { icon: null, text: "Could not save — change it again to retry" }
      : hasSaved
        ? {
            icon: <Check aria-hidden className="size-3.5 text-success" />,
            text: "All changes saved live",
          }
        : { icon: null, text: "Changes save as you type" };

  return (
    <div className="p-4">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <h1 className="text-title-lg font-semibold text-ink">Settings</h1>
        <p role="status" className="flex items-center gap-1 text-body-sm text-muted">
          {saveStatus.icon}
          {saveStatus.text}
        </p>
      </div>

      <div className="mt-4 flex flex-col gap-4 md:flex-row">
        <nav aria-label="Settings sections" className="shrink-0 md:w-48">
          {GROUPS.map((group) => (
            <div key={group} className="mb-3">
              <h2 className="mb-1 px-2 font-mono text-mono-sm tracking-wide text-faint uppercase">
                {group}
              </h2>
              <ul className="flex flex-row flex-wrap gap-0.5 md:flex-col md:flex-nowrap">
                {SECTIONS.filter((s) => s.group === group).map((s) => (
                  <li key={s.id}>
                    <button
                      type="button"
                      aria-current={selected === s.id ? "page" : undefined}
                      onClick={() => setSelected(s.id)}
                      className={cn(
                        "h-8 rounded-control px-2 text-left text-body-sm transition-colors md:w-full",
                        selected === s.id
                          ? "bg-surface-2 font-medium text-ink"
                          : "text-muted hover:bg-surface-2 hover:text-ink",
                      )}
                    >
                      {s.label}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </nav>

        <div className="min-w-0 flex-1">
          {active.render ? (
            active.render({
              data: activeData,
              save,
              vocab,
              slotGranularityMin: typeof slotGranularity === "number" ? slotGranularity : 15,
            })
          ) : (
            <section aria-label={active.label}>
              <h2 className="text-title-md font-semibold text-ink">{active.label}</h2>
              <p className="mt-2 text-body-sm text-muted">
                This section lands in the next WEB-24 slice on the same shell.
              </p>
            </section>
          )}
          <VersionFooter />
        </div>
      </div>
    </div>
  );
}
