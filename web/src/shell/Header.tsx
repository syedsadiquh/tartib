"use client";

import { ArrowLeftRight, Plus } from "lucide-react";
import type { Ref } from "react";
import { useToday } from "@/api/hooks/useSchedule";
import { useRunPlan } from "@/api/hooks/usePlanActions";
import { usePulseOnIncrease } from "@/api/hooks/useLiveVersion";
import { Button, SurfacePanel } from "@/design/components";
import { cn } from "@/lib/cn";
import { useNavigate, withFlag } from "./useNavigate";

const VIEW_LINKS = [
  { label: "Day", href: "/today" },
  { label: "Week", href: "/week" },
  { label: "List", href: "/tasks" },
] as const;

/**
 * The desktop page header (frames: an 816×99 panel, title and subtitle on the
 * left, controls on the right).
 *
 * The title is the route's name from the nav table; the line under it is the
 * screen's own summary of the day — the date, what is left, how many habits
 * still need attention — which is why it arrives through a slot
 * (`ShellHeaderSubtitle`) rather than as a prop here.
 *
 * The re-plan badge reads `ask_count` from `/today.plan`, i.e. how many
 * proposed changes need a decision. With nothing proposed it runs the planner
 * and opens review mode, exactly as plan 07 §3.2 describes; the run itself is
 * queued, so the click does not wait for the engine.
 */
export function Header({
  title,
  pathname,
  subtitleSlotRef,
}: {
  title: string;
  pathname: string;
  /** Portal target for the screen's subtitle line. */
  subtitleSlotRef?: Ref<HTMLDivElement>;
}) {
  const navigate = useNavigate();
  const { data } = useToday();
  const runPlan = useRunPlan();
  const askCount = data?.plan.ask_count ?? 0;
  // 0 → n is the transition that matters: a proposal arrived and needs a
  // decision. The badge pulses so it is not just a number changing.
  const pulsing = usePulseOnIncrease(askCount);

  const openReview = () => navigate(withFlag(pathname, "review"));

  const onReplan = async () => {
    if (askCount === 0) {
      // Nothing to review yet: ask the engine for a proposal, then open the
      // review surface so the result has somewhere to appear.
      try {
        await runPlan.mutateAsync();
      } catch {
        return; // the mutation surface reports its own error; stay put
      }
    }
    openReview();
  };

  return (
    <header data-testid="shell-header" className="shrink-0">
      <SurfacePanel radius={22}>
        <div className="flex min-h-[57px] flex-wrap items-center gap-x-3 gap-y-2 px-[26px] py-[21px]">
          <div className="min-w-0">
            <h1 className="truncate text-headline-lg font-semibold tracking-tight text-ink">
              {title}
            </h1>
            <div ref={subtitleSlotRef} />
          </div>

          <div className="ml-auto flex flex-wrap items-center gap-2">
            <nav
              aria-label="Views"
              className="hidden items-center gap-0.5 rounded-control bg-surface-2 p-1 md:flex"
            >
              {VIEW_LINKS.map((link) => {
                const active = pathname === link.href || pathname.startsWith(`${link.href}/`);
                return (
                  <button
                    key={link.label}
                    type="button"
                    onClick={() => navigate(link.href)}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "h-[30px] rounded-control px-3 text-label-lg font-medium transition-colors",
                      active ? "bg-surface-3 text-ink" : "text-muted hover:text-ink",
                    )}
                  >
                    {link.label}
                  </button>
                );
              })}
            </nav>
            <Button
              variant="secondary"
              size="sm"
              onClick={onReplan}
              loading={runPlan.isPending}
              icon={<ArrowLeftRight aria-hidden className="size-3.5" />}
              aria-label={askCount > 0 ? `Review ${askCount} plan changes` : "Re-plan"}
              className={pulsing ? "ring-2 ring-amber transition-shadow" : undefined}
            >
              {askCount > 0 ? `Re-plan · ${askCount}` : "Re-plan"}
            </Button>
            <Button
              variant="primary"
              size="sm"
              onClick={() => navigate(withFlag(pathname, "capture"))}
              icon={<Plus aria-hidden className="size-3.5" />}
              aria-label="Capture"
              title="Capture (⌘N)"
              className="shadow-card"
            >
              <span className="hidden md:inline">Capture</span>
            </Button>
          </div>
        </div>
      </SurfacePanel>
    </header>
  );
}
