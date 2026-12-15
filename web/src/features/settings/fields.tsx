"use client";

import { useState, type ReactNode } from "react";
import { Button, ConfirmDialog, Switch } from "@/design/components";
import { useResetSettingsSection } from "@/api/hooks/useMe";
import { cn } from "@/lib/cn";

/**
 * Settings field kit (WEB-24): every field saves on change through the
 * section PATCH the screen owns; text/number/time save on blur. Labels are
 * the visible text and the accessible name (aria-label mirrors them).
 */

export type SaveSection = (section: string, data: Record<string, unknown>) => void;

const FIELD_CLASS =
  "h-9 w-full rounded-control border border-hairline bg-surface-2 px-2 text-body-sm text-ink";
const LABEL_CLASS = "text-label-sm font-semibold tracking-[0.6px] text-muted uppercase";

export function SectionShell({
  section,
  title,
  intro,
  children,
}: {
  section: string;
  title: string;
  intro?: string;
  children: ReactNode;
}) {
  const reset = useResetSettingsSection();
  const [confirming, setConfirming] = useState(false);
  return (
    <section aria-label={title} className="flex flex-col gap-4">
      <div>
        <h2 className="text-title-md font-semibold text-ink">{title}</h2>
        {intro ? <p className="mt-0.5 text-body-sm text-muted">{intro}</p> : null}
      </div>
      {children}
      <div className="border-t border-hairline pt-3">
        <Button
          size="sm"
          variant="ghost"
          onClick={() => setConfirming(true)}
          disabled={reset.isPending}
        >
          Reset to defaults
        </Button>
      </div>
      <ConfirmDialog
        open={confirming}
        onOpenChange={setConfirming}
        title={`Reset ${title.toLowerCase()}?`}
        consequence={`Every value in this section returns to its seeded default. Other sections are untouched.`}
        confirmLabel="Reset section"
        destructive
        loading={reset.isPending}
        onConfirm={() => reset.mutate(section, { onSuccess: () => setConfirming(false) })}
      />
    </section>
  );
}

export function FieldGrid({ children }: { children: ReactNode }) {
  return <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">{children}</div>;
}

export function TextField({
  label,
  value,
  onSave,
  hint,
}: {
  label: string;
  value: string;
  onSave: (value: string) => void;
  hint?: string;
}) {
  return (
    <label className="flex flex-col gap-1">
      <span className={LABEL_CLASS}>{label}</span>
      <input
        aria-label={label}
        className={FIELD_CLASS}
        defaultValue={value}
        key={value}
        onBlur={(e) => {
          if (e.target.value !== value) onSave(e.target.value);
        }}
      />
      {hint ? <span className="text-label-sm text-muted">{hint}</span> : null}
    </label>
  );
}

export function NumberField({
  label,
  value,
  onSave,
  min,
  hint,
}: {
  label: string;
  value: number;
  onSave: (value: number) => void;
  min?: number;
  hint?: string;
}) {
  return (
    <label className="flex flex-col gap-1">
      <span className={LABEL_CLASS}>{label}</span>
      <input
        aria-label={label}
        type="number"
        min={min}
        className={FIELD_CLASS}
        defaultValue={value}
        key={value}
        onBlur={(e) => {
          const v = Number(e.target.value);
          if (e.target.value && Number.isFinite(v) && v !== value) onSave(v);
        }}
      />
      {hint ? <span className="text-label-sm text-muted">{hint}</span> : null}
    </label>
  );
}

export function TimeField({
  label,
  value,
  onSave,
}: {
  label: string;
  value: string;
  onSave: (value: string) => void;
}) {
  return (
    <label className="flex flex-col gap-1">
      <span className={LABEL_CLASS}>{label}</span>
      <input
        aria-label={label}
        type="time"
        className={FIELD_CLASS}
        defaultValue={value.slice(0, 5)}
        key={value}
        onBlur={(e) => {
          if (e.target.value && `${e.target.value}:00` !== value) onSave(`${e.target.value}:00`);
        }}
      />
    </label>
  );
}

export function SelectField({
  label,
  value,
  options,
  onSave,
  allowEmpty,
}: {
  label: string;
  value: string;
  options: { value: string; label: string }[];
  onSave: (value: string | null) => void;
  allowEmpty?: boolean;
}) {
  return (
    <label className="flex flex-col gap-1">
      <span className={LABEL_CLASS}>{label}</span>
      <select
        aria-label={label}
        className={FIELD_CLASS}
        value={value}
        onChange={(e) => onSave(allowEmpty && e.target.value === "" ? null : e.target.value)}
      >
        {allowEmpty ? <option value="">—</option> : null}
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  );
}

export function SwitchField({
  label,
  description,
  checked,
  onSave,
  disabled,
}: {
  label: string;
  description?: string;
  checked: boolean;
  onSave: (value: boolean) => void;
  disabled?: boolean;
}) {
  return (
    <Switch
      label={label}
      description={description}
      checked={checked}
      disabled={disabled}
      onCheckedChange={onSave}
    />
  );
}

export function Banner({
  children,
  tone = "info",
}: {
  children: ReactNode;
  tone?: "info" | "warning";
}) {
  return (
    <p
      className={cn(
        "rounded-card border px-3 py-2 text-body-sm",
        tone === "warning"
          ? "border-warning/40 bg-warning/10 text-ink"
          : "border-hairline bg-surface-2 text-muted",
      )}
    >
      {children}
    </p>
  );
}
