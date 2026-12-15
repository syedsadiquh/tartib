"use client";

import { useState, type ReactNode } from "react";
import { AlertTriangle, CircleCheck } from "lucide-react";
import { Button, Card, ErrorState, Skeleton, formatDuration } from "@/design/components";
import {
  useAgentProposals,
  useApplyLever,
  useDecideAgentProposal,
  useDecisions,
  useTaskLevers,
  type DecisionFlag,
} from "@/api/hooks/useDecisions";
import { useTask } from "@/api/hooks/useTasks";
import { usePatchTask } from "@/api/hooks/useTaskActions";
import { useUnpinPlacement } from "@/api/hooks/usePlacementActions";
import { useCalendars } from "@/api/hooks/useCapture";
import { useSettings, useTimezone } from "@/api/hooks/useMe";
import { fmtDay } from "@/lib/time";
import { cn } from "@/lib/cn";

const FIELD_CLASS =
  "h-9 w-full rounded-control border border-hairline bg-surface-2 px-2 text-body-sm text-ink";
const LABEL_CLASS = "text-label-sm font-semibold tracking-[0.6px] text-muted uppercase";

/**
 * Decisions (WEB-21): everything that needs the user, grouped — overload
 * cards with one-tap levers, tasks missing fields with inline editors,
 * blocked/pinned conflicts, held agent proposals, prayer drift. Empty
 * state says the plan is honest. Nothing here silently resolves: every
 * action is the user's tap, with the server's undo toast.
 */
export function DecisionsScreen() {
  const timeZone = useTimezone();
  const decisions = useDecisions();
  const proposals = useAgentProposals();
  const [selectedOverload, setSelectedOverload] = useState<DecisionFlag | null>(null);

  if (decisions.isLoading) return <Skeleton lines={8} className="p-4" />;
  if (decisions.isError || !decisions.data) {
    return (
      <ErrorState
        title="Decisions did not load"
        message="The grouped flags could not be read."
        onRetry={() => void decisions.refetch()}
      />
    );
  }

  const data = decisions.data;
  const byGroup = (group: DecisionFlag["group"]) => data.flags.filter((f) => f.group === group);
  const pendingProposals = (proposals.data?.proposals ?? []).filter((p) => p.status === "pending");
  const nothing =
    data.flags.length === 0 && pendingProposals.length === 0 && data.import_batches_pending === 0;
  const mathFlag = selectedOverload ?? byGroup("overload")[0] ?? null;

  const groupShell = (label: string, status: ReactNode, children: ReactNode): ReactNode => (
    <Card className="p-4">
      <div className="mb-3 flex items-center justify-between gap-2">
        <h2 className="text-label-sm font-semibold tracking-[0.6px] text-muted uppercase">
          {label}
        </h2>
        <span className="text-label-sm text-muted">{status}</span>
      </div>
      <div className="flex flex-col gap-2">{children}</div>
    </Card>
  );

  return (
    <div className="grid items-start gap-4 p-4 lg:grid-cols-[minmax(0,680px)_320px]">
      <div className="flex min-w-0 flex-col gap-4">
        <p className="text-body-sm text-muted">Everything that needs you, in one place.</p>

        {nothing ? (
          <Card className="p-4">
            <p className="text-body-md text-ink">Nothing needs you. The plan is honest.</p>
          </Card>
        ) : null}

        {byGroup("overload").length
          ? groupShell(
              `Overload · ${byGroup("overload").length} flagged`,
              <span className="font-semibold text-danger">Priority #4 · Task</span>,
              byGroup("overload").map((flag) => (
                <OverloadCard
                  key={`${flag.code}-${flag.subject_id}`}
                  flag={flag}
                  timeZone={timeZone}
                  selected={selectedOverload?.subject_id === flag.subject_id}
                  onSelect={() => setSelectedOverload(flag)}
                />
              )),
            )
          : null}

        {byGroup("needs_fields").length
          ? groupShell(
              `Needs fields · ${byGroup("needs_fields").length} tasks`,
              <span className="font-semibold text-success">Save-on-change</span>,
              byGroup("needs_fields").map((flag) => (
                <NeedsFieldsCard key={`${flag.code}-${flag.subject_id}`} flag={flag} />
              )),
            )
          : null}

        {byGroup("blocked").length
          ? groupShell(
              "Blocked · Dependencies & pins",
              `${byGroup("blocked").length} item${byGroup("blocked").length === 1 ? "" : "s"}`,
              byGroup("blocked").map((flag) => (
                <BlockedCard key={`${flag.code}-${flag.subject_id}`} flag={flag} />
              )),
            )
          : null}

        {pendingProposals.length
          ? groupShell(
              "Agent proposals · Held actions",
              `${pendingProposals.length} waiting`,
              pendingProposals.map((proposal) => (
                <AgentProposalCard
                  key={proposal.id}
                  id={proposal.id}
                  summary={proposal.summary}
                  kind={proposal.kind}
                />
              )),
            )
          : null}

        {byGroup("prayer").length ? (
          <section aria-label="Prayer drift" className="flex flex-col gap-2">
            {byGroup("prayer").map((flag) => (
              <div
                key={`${flag.code}-${flag.subject_id}`}
                className="rounded-panel border border-warning/40 bg-warning/10 p-4 shadow-card"
              >
                <p className="flex items-center gap-2 text-body-md font-semibold text-ink">
                  <AlertTriangle aria-hidden className="size-4 shrink-0 text-warning" />{" "}
                  {flag.title}
                </p>
                <p className="mt-1 text-body-sm text-muted">{flag.detail}</p>
                <a
                  href="/prayers"
                  className="mt-3 inline-flex h-8 items-center rounded-full border border-hairline bg-surface-2 px-3.5 text-label-lg font-semibold text-ink hover:bg-surface-3"
                >
                  Prayer settings
                </a>
              </div>
            ))}
          </section>
        ) : null}

        {data.import_batches_pending > 0 ? (
          <p className="text-body-sm text-muted">
            {data.import_batches_pending} import batch
            {data.import_batches_pending === 1 ? "" : "es"} waiting for review.
          </p>
        ) : null}
      </div>

      <aside aria-label="How decisions work" className="flex flex-col gap-4 lg:sticky lg:top-4">
        <Card className="p-4">
          <h2 className="text-title-sm font-semibold text-ink">The shrink rule</h2>
          <p className="mt-1 text-body-sm text-muted">
            Prayers never shrink. Habits compress toward their minimum first; a task keeps its
            deadline and flags whatever could not fit. Levers trade one of those off explicitly —
            your tap, undoable.
          </p>
        </Card>
        {mathFlag ? (
          <Card className="p-4">
            <h2 className="text-label-sm font-semibold tracking-[0.6px] text-muted uppercase">
              Shrink math · {mathFlag.title}
            </h2>
            <dl className="mt-2 flex flex-col gap-1.5 text-body-sm">
              <div className="flex justify-between">
                <dt className="text-muted">Needed</dt>
                <dd className="tabular-nums text-ink">
                  {formatDuration(mathFlag.needed_min ?? 0)}
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-muted">Placed</dt>
                <dd className="tabular-nums text-ink">
                  {formatDuration(mathFlag.placed_min ?? 0)}
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-muted">Still short</dt>
                <dd className="font-semibold tabular-nums text-danger">
                  {formatDuration(mathFlag.short_min ?? 0)}
                </dd>
              </div>
            </dl>
          </Card>
        ) : null}
        <Card className="p-4">
          <h2 className="text-title-sm font-semibold text-ink">Undo, not confirmation</h2>
          <p className="mt-1 text-body-sm text-muted">
            Every lever applies immediately with single-tap Undo. Only Google Calendar sync or habit
            deletion asks to confirm.
          </p>
        </Card>
      </aside>
    </div>
  );
}

function OverloadCard({
  flag,
  timeZone,
  selected,
  onSelect,
}: {
  flag: DecisionFlag;
  timeZone: string;
  selected: boolean;
  onSelect: () => void;
}) {
  const levers = useTaskLevers(flag.subject_id, true);
  const applyLever = useApplyLever();

  return (
    <div
      className={cn(
        "rounded-card border border-danger/40 bg-danger/10 p-3",
        selected && "ring-2 ring-primary/50",
      )}
    >
      <button
        type="button"
        className="block w-full text-left"
        onClick={onSelect}
        aria-pressed={selected}
      >
        <p className="flex items-center gap-2 text-body-md font-medium text-ink">
          <CircleCheck aria-hidden className="size-4 shrink-0 text-primary" />
          <span className="min-w-0 flex-1 truncate">{flag.title}</span>
          <span className="shrink-0 rounded-full bg-danger/15 px-2 py-0.5 text-label-sm font-semibold whitespace-nowrap text-danger">
            Flagged
          </span>
        </p>
        <p className="mt-1 text-body-sm text-muted tabular-nums">
          needs {formatDuration(flag.needed_min ?? 0)} · placed{" "}
          {formatDuration(flag.placed_min ?? 0)} ·{" "}
          <strong className="font-semibold text-danger">
            {formatDuration(flag.short_min ?? 0)} short
          </strong>
          {flag.deadline ? ` · due ${fmtDay(flag.deadline, timeZone)}` : ""}
        </p>
        {flag.detail ? <p className="mt-1 text-body-sm text-muted">{flag.detail}</p> : null}
      </button>
      <p className="mt-3 text-label-sm font-semibold tracking-[0.6px] text-muted uppercase">
        Levers · One-tap with undo
      </p>
      <div className="mt-1.5 flex flex-col gap-1.5">
        {levers.isLoading ? <Skeleton lines={3} /> : null}
        {levers.isError ? (
          <p className="text-body-sm text-danger">Levers could not be loaded.</p>
        ) : null}
        {(levers.data?.levers ?? []).map((lever) => (
          <div
            key={lever.lever}
            className="flex items-center justify-between gap-2 rounded-card border border-hairline bg-surface-1 px-3 py-2"
          >
            <div className="min-w-0">
              <p className="text-body-sm font-medium text-ink">{lever.label}</p>
              <p className="text-label-sm text-muted line-clamp-2">
                {lever.effect_text} · Cost: {lever.cost_text}
              </p>
            </div>
            <span className="flex shrink-0 items-center gap-2">
              {lever.clears_flag ? (
                <span className="rounded-full bg-habit-bg px-2 py-0.5 text-label-sm font-semibold whitespace-nowrap text-habit">
                  Clears flag
                </span>
              ) : null}
              <Button
                size="sm"
                disabled={applyLever.isPending}
                onClick={() =>
                  applyLever.mutate({
                    taskId: flag.subject_id,
                    lever: lever.lever,
                    params: lever.params,
                  })
                }
              >
                Apply
              </Button>
            </span>
          </div>
        ))}
        {!levers.isLoading && (levers.data?.levers.length ?? 0) === 0 ? (
          <p className="text-body-sm text-muted">
            No levers for this one — push the deadline from the task itself.
          </p>
        ) : null}
      </div>
      <p className="mt-2 text-label-sm text-muted">
        If you do nothing: {flag.title} keeps its flag. Exactly one reminder tomorrow morning — not
        hourly.
      </p>
    </div>
  );
}

function NeedsFieldsCard({ flag }: { flag: DecisionFlag }) {
  const task = useTask(flag.subject_id);
  const patch = usePatchTask();
  const calendars = useCalendars();
  const settings = useSettings();
  const vocabulary = Array.isArray(settings.data?.["vocabulary"])
    ? (settings.data["vocabulary"] as { kind: string; key: string; label?: string }[])
    : [];
  const priorities = vocabulary.filter((v) => v.kind === "priority");
  const priorityOptions = priorities.length
    ? priorities
    : [
        { kind: "priority", key: "high" },
        { kind: "priority", key: "medium" },
        { kind: "priority", key: "low" },
      ];
  const save = (body: Parameters<typeof patch.mutate>[0]["body"]) =>
    patch.mutate({ taskId: flag.subject_id, body });

  return (
    <div className="rounded-card border border-hairline bg-surface-2 p-3">
      <p className="text-body-md font-medium text-ink">{flag.title}</p>
      {flag.detail ? <p className="mt-1 text-body-sm text-muted">{flag.detail}</p> : null}
      {task.isLoading ? <Skeleton lines={2} className="mt-2" /> : null}
      {task.data ? (
        <div className="mt-2 flex flex-wrap gap-3">
          {task.data.est_min == null ? (
            <label className="flex w-32 flex-col gap-1">
              <span className={LABEL_CLASS}>Estimate (min)</span>
              <input
                aria-label={`Estimate minutes for ${flag.title}`}
                type="number"
                min={5}
                step={5}
                className={FIELD_CLASS}
                defaultValue=""
                onBlur={(e) => {
                  const v = Number(e.target.value);
                  if (e.target.value && Number.isFinite(v) && v > 0) save({ est_min: v });
                }}
              />
            </label>
          ) : null}
          {task.data.priority_key == null ? (
            <label className="flex w-36 flex-col gap-1">
              <span className={LABEL_CLASS}>Priority</span>
              <select
                aria-label={`Priority for ${flag.title}`}
                className={FIELD_CLASS}
                defaultValue=""
                onChange={(e) => e.target.value && save({ priority_key: e.target.value })}
              >
                <option value="">—</option>
                {priorityOptions.map((v) => (
                  <option key={v.key} value={v.key}>
                    {v.label ?? v.key}
                  </option>
                ))}
              </select>
            </label>
          ) : null}
          {task.data.calendar_id == null ? (
            <label className="flex w-48 flex-col gap-1">
              <span className={LABEL_CLASS}>Calendar</span>
              <select
                aria-label={`Calendar for ${flag.title}`}
                className={FIELD_CLASS}
                defaultValue=""
                onChange={(e) => e.target.value && save({ calendar_id: e.target.value })}
              >
                <option value="">—</option>
                {(Array.isArray(calendars.data) ? calendars.data : []).map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.summary}
                  </option>
                ))}
              </select>
            </label>
          ) : null}
        </div>
      ) : null}
      <a
        href={`/tasks/${flag.subject_id}`}
        className="mt-2 inline-block text-body-sm font-medium text-primary underline"
      >
        Open task
      </a>
    </div>
  );
}

function BlockedCard({ flag }: { flag: DecisionFlag }) {
  const task = useTask(flag.code === "PINNED_CONFLICT" ? flag.subject_id : undefined);
  const unpin = useUnpinPlacement();
  const pinned = (task.data?.placements ?? []).filter((p) => p.pinned);

  return (
    <div className="rounded-card border border-hairline bg-surface-2 p-3">
      <p className="text-body-md font-medium text-ink">{flag.title}</p>
      {flag.detail ? <p className="mt-1 text-body-sm text-muted">{flag.detail}</p> : null}
      {flag.blocked_by.length ? (
        <p className="mt-1 text-body-sm text-muted">
          Blocked by {flag.blocked_by.length} task{flag.blocked_by.length === 1 ? "" : "s"} — starts
          only after they land.
        </p>
      ) : null}
      <div className="mt-2 flex gap-2">
        <a
          href={`/tasks/${flag.subject_id}`}
          className="text-body-sm font-medium text-primary underline"
        >
          Open task
        </a>
        {pinned.map((placement) => (
          <Button
            key={placement.id}
            size="sm"
            variant="secondary"
            disabled={unpin.isPending}
            onClick={() => unpin.mutate({ placementId: placement.id })}
          >
            Unpin
          </Button>
        ))}
      </div>
    </div>
  );
}

function AgentProposalCard({ id, summary, kind }: { id: string; summary: string; kind: string }) {
  const decide = useDecideAgentProposal();
  return (
    <div className="rounded-card border border-hairline bg-surface-2 p-3">
      <p className="text-body-md text-ink">{summary}</p>
      <p className="mt-0.5 text-label-sm text-muted uppercase">{kind}</p>
      <div className="mt-2 flex gap-2">
        <Button
          size="sm"
          variant="secondary"
          disabled={decide.isPending}
          onClick={() => decide.mutate({ proposalId: id, decision: "reject" })}
        >
          Reject
        </Button>
        <Button
          size="sm"
          disabled={decide.isPending}
          onClick={() => decide.mutate({ proposalId: id, decision: "approve" })}
        >
          Approve
        </Button>
      </div>
    </div>
  );
}
