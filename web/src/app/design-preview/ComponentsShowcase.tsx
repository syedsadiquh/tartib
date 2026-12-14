"use client";

import { useState } from "react";
import { ArrowRight, Plus, Sparkles } from "lucide-react";
import { toastUndo } from "@/lib/undo";
import {
  Badge,
  Button,
  Card,
  Checkbox,
  Chip,
  Combobox,
  ConfirmDialog,
  ContextMenu,
  ContextMenuItem,
  DateInput,
  Drawer,
  DropdownMenu,
  DropdownMenuItem,
  DropdownMenuSeparator,
  Duration,
  EmptyState,
  ErrorState,
  IconButton,
  Kbd,
  LongPress,
  MarkerAI,
  MarkerAuto,
  NumberStepper,
  Popover,
  Section,
  SegmentedProgress,
  Select,
  Sheet,
  Skeleton,
  Stat,
  StreakDots,
  Switch,
  Time,
  TimeInput,
} from "@/design/components";

/**
 * Every component in every state (WEB-02 "Done when"), rendered inside a theme
 * panel so the same grid can be read in dark and light.
 *
 * The timezone is pinned here only because the preview has no settings payload:
 * WEB-04's `useSettings` supplies the real value everywhere else.
 */

const PREVIEW_TZ = "Asia/Kolkata";
const SAMPLE_INSTANT = "2026-11-22T07:50:00Z";

function Row({ name, children }: { name: string; children: React.ReactNode }) {
  return (
    <div data-testid="component-row" data-component={name} className="flex flex-col gap-2">
      <code className="text-mono-sm font-mono text-[var(--muted)]">{name}</code>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
    </div>
  );
}

export function ComponentsShowcase() {
  const [sheetOpen, setSheetOpen] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [portalNode, setPortalNode] = useState<HTMLDivElement | null>(null);
  const [autoApprove, setAutoApprove] = useState(true);
  const [revised, setRevised] = useState(false);
  const [timeZone, setTimeZone] = useState("asia-kolkata");
  const [calendar, setCalendar] = useState("prayers");
  const [buffer, setBuffer] = useState(10);
  const [bedtime, setBedtime] = useState("21:05");
  const [planFor, setPlanFor] = useState("2026-12-14");
  const [held, setHeld] = useState(0);

  return (
    <div className="mt-6">
      <h3 className="text-label-sm font-semibold uppercase tracking-wide text-[var(--muted)]">
        Components — every state
      </h3>

      <div className="mt-3 flex flex-col gap-4">
        <Row name="Button">
          <Button>Primary</Button>
          <Button variant="secondary">Secondary</Button>
          <Button variant="ghost">Ghost</Button>
          <Button variant="danger">Danger</Button>
          <Button variant="gold" icon={<Sparkles aria-hidden className="size-4" />}>
            Capture
          </Button>
          <Button loading>Loading</Button>
          <Button disabled>Disabled</Button>
          <Button size="sm">Small</Button>
        </Row>

        <Row name="IconButton">
          <IconButton aria-label="Add task" variant="secondary">
            <Plus aria-hidden />
          </IconButton>
          <IconButton aria-label="Open task">
            <ArrowRight aria-hidden />
          </IconButton>
        </Row>

        <Row name="Badge">
          <Badge tone="high" />
          <Badge tone="med" />
          <Badge tone="low" />
          <Badge tone="new" />
          <Badge tone="moved" />
          <Badge tone="flag" />
          <Badge tone="held" />
          <Badge tone="auto" />
          <Badge tone="ai" />
          <Badge count={3} />
          <Badge count={12} />
        </Row>

        <Row name="MarkerAI / MarkerAuto">
          <MarkerAI tokenName="plan.overload_flag" at={SAMPLE_INSTANT} timeZone={PREVIEW_TZ} />
          <MarkerAuto tokenName="prayer.window" at={SAMPLE_INSTANT} timeZone={PREVIEW_TZ} />
        </Row>

        <Row name="Duration / Time / Kbd">
          <Duration minutes={105} />
          <Duration minutes={105} compact />
          <Duration minutes={45} />
          <Time value={SAMPLE_INSTANT} timeZone={PREVIEW_TZ} />
          <Time value={SAMPLE_INSTANT} timeZone={PREVIEW_TZ} withZone />
          <span className="flex items-center gap-1 text-body-sm text-[var(--muted)]">
            Open the palette <Kbd>⌘K</Kbd>
          </span>
        </Row>

        <Row name="Card / Section / Stat">
          <Card title="Next up" className="w-64">
            <p className="text-body-sm text-[var(--muted)]">DBMS revision · 2h</p>
          </Card>
          <div className="w-64">
            <Section title="Today" action={<Badge count={3} />}>
              <p className="text-body-sm text-[var(--muted)]">Three items scheduled.</p>
            </Section>
          </div>
          <Stat label="Focus" value="3h 20m" hint="of 4h" />
        </Row>

        <Row name="Skeleton">
          <div className="w-64">
            <Skeleton lines={3} />
          </div>
        </Row>

        <Row name="EmptyState">
          <div className="w-72">
            <EmptyState
              title="Nothing scheduled yet"
              body="Add one task or let it import your calendar."
              action={<Button size="sm">Add task</Button>}
            />
          </div>
        </Row>

        <Row name="ErrorState">
          <div className="w-72">
            <ErrorState message="The plan could not be loaded." onRetry={() => {}} />
          </div>
        </Row>

        <Row name="Switch / Checkbox / Select">
          <div className="w-72">
            <Switch
              checked={autoApprove}
              onCheckedChange={setAutoApprove}
              label="Auto-approve safe moves"
              description="Only changes that never move a prayer."
            />
          </div>
          <div className="w-72">
            <Checkbox
              checked={revised}
              onCheckedChange={setRevised}
              label="Revise DBMS"
              description="Two subtasks, one left."
            />
          </div>
          <div className="w-72">
            <Select
              container={portalNode}
              value={timeZone}
              onValueChange={setTimeZone}
              label="Timezone"
              items={[
                { value: "asia-kolkata", label: "Asia/Kolkata" },
                { value: "europe-london", label: "Europe/London" },
                { value: "utc", label: "UTC" },
              ]}
            />
          </div>
        </Row>

        <Row name="Combobox / NumberStepper">
          <div className="w-72">
            <Combobox
              value={calendar}
              onValueChange={setCalendar}
              label="Calendar"
              placeholder="Search a calendar…"
              items={[
                { value: "primary", label: "Primary", hint: "Google" },
                { value: "prayers", label: "Prayers", hint: "Google" },
                { value: "study", label: "Study — DBMS", hint: "Local" },
                { value: "habits", label: "Habits", hint: "Local" },
                { value: "work", label: "Work — placements", hint: "Google" },
              ]}
            />
          </div>
          <div className="w-48">
            <NumberStepper
              value={buffer}
              onChange={setBuffer}
              label="Buffer"
              min={0}
              max={60}
              step={5}
              unit="min"
            />
          </div>
        </Row>

        <Row name="TimeInput / DateInput">
          <div className="w-40">
            <TimeInput
              value={bedtime}
              onValueChange={setBedtime}
              label="Bedtime"
              // 5 minutes in the preview; real screens read slot granularity
              // from settings (SET-0), never from a constant like this.
              stepMinutes={5}
            />
          </div>
          <div className="w-48">
            <DateInput
              value={planFor}
              onValueChange={setPlanFor}
              label="Plan for"
              min="2026-12-01"
              max="2026-12-31"
            />
          </div>
        </Row>

        <Row name="Chip / SegmentedProgress / StreakDots">
          <div className="flex w-72 flex-wrap gap-1.5">
            <Chip variant="prayer">Asr 17:40</Chip>
            <Chip variant="task" onClick={() => {}} editLabel="Edit the 45m chip">
              45m
            </Chip>
            <Chip variant="habit">Quran</Chip>
            <Chip variant="meeting">Standup</Chip>
            <Chip variant="flag">Exam 21 Dec</Chip>
          </div>
          <div className="w-56">
            <SegmentedProgress
              label="Subtasks"
              segments={[
                { id: "a", weight: 40, done: true },
                { id: "b", weight: 5, done: true },
                { id: "c", weight: 5, done: false },
                { id: "d", weight: 5, done: false },
              ]}
            />
          </div>
          <div>
            <StreakDots
              label="Quran reading"
              days={[
                { date: "2026-12-08", state: "full" },
                { date: "2026-12-09", state: "full" },
                { date: "2026-12-10", state: "compressed" },
                { date: "2026-12-11", state: "skipped" },
                { date: "2026-12-12", state: "missed" },
                { date: "2026-12-13", state: "gap" },
                { date: "2026-12-14", state: "full" },
              ]}
            />
          </div>
        </Row>

        <Row name="LongPress / Toast">
          <LongPress onLongPress={() => setHeld((count) => count + 1)}>
            <div
              data-testid="long-press-target"
              className="w-56 cursor-pointer rounded-card border border-dashed border-hairline bg-surface-2 p-3 text-body-sm text-muted"
            >
              Hold me (or right-click) — fired {held}×
            </div>
          </LongPress>
          <Button
            variant="secondary"
            size="sm"
            onClick={() =>
              toastUndo("Task moved to 18:00", {
                token: "preview",
                expires_at: new Date(Date.now() + 60_000).toISOString(),
              })
            }
          >
            Show undo toast
          </Button>
        </Row>

        <Row name="Popover / DropdownMenu / ContextMenu">
          <Popover
            container={portalNode}
            trigger={
              <Button variant="secondary" size="sm">
                Why?
              </Button>
            }
          >
            <p className="text-body-sm text-[var(--muted)]">
              The meeting is fixed, so the task moved after it.
            </p>
          </Popover>
          <DropdownMenu
            container={portalNode}
            trigger={
              <IconButton aria-label="Block actions" variant="secondary" size="sm">
                <Plus aria-hidden />
              </IconButton>
            }
          >
            <DropdownMenuItem label="Skip today" shortcut="↵" onSelect={() => {}} />
            <DropdownMenuItem label="Skip until tomorrow" shortcut="⌥↵" onSelect={() => {}} />
            <DropdownMenuSeparator />
            <DropdownMenuItem label="Delete" destructive onSelect={() => {}} />
          </DropdownMenu>
          <ContextMenu
            container={portalNode}
            trigger={
              <div className="rounded-card border border-dashed border-hairline px-3 py-2 text-body-sm text-[var(--muted)]">
                Right-click this block
              </div>
            }
          >
            <ContextMenuItem label="Pin" onSelect={() => {}} />
            <ContextMenuItem label="Mark done" shortcut="⌘↵" onSelect={() => {}} />
          </ContextMenu>
        </Row>

        <Row name="Sheet / ConfirmDialog / Drawer">
          <Button variant="secondary" size="sm" onClick={() => setSheetOpen(true)}>
            Open sheet
          </Button>
          <Button variant="danger" size="sm" onClick={() => setConfirmOpen(true)}>
            Confirm delete
          </Button>
          <div ref={setPortalNode} />
          <Drawer
            open
            onClose={() => {}}
            title="DBMS revision"
            className="w-72"
            footer={
              <Button size="sm" variant="secondary">
                Close
              </Button>
            }
          >
            <p className="text-body-sm text-[var(--muted)]">
              Right panel inside the layout — no overlay, no focus trap.
            </p>
          </Drawer>
          <Sheet
            open={sheetOpen}
            onOpenChange={setSheetOpen}
            side="bottom"
            title="Capture"
            description="Portalled into this panel so the sheet inherits its theme."
            container={portalNode}
            footer={
              <Button size="sm" variant="gold">
                Commit
              </Button>
            }
          >
            <p className="text-body-sm text-[var(--muted)]">Drag the handle down, or press Esc.</p>
          </Sheet>
          <ConfirmDialog
            open={confirmOpen}
            onOpenChange={setConfirmOpen}
            title="Delete this plan?"
            consequence="This removes 3 events from your Google Calendar, including DBMS revision."
            confirmLabel="Delete plan"
            onConfirm={() => setConfirmOpen(false)}
          />
        </Row>
      </div>
    </div>
  );
}
