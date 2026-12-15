"use client";

import { ArrowLeftRight, Plus } from "lucide-react";
import { useToday } from "@/api/hooks/useSchedule";
import { useRunPlan } from "@/api/hooks/usePlanActions";
import { usePulseOnIncrease } from "@/api/hooks/useLiveVersion";
import { Button, SquirclePanel } from "@/design/components";
import { cn } from "@/lib/cn";
import { useNavigate, withFlag } from "./useNavigate";

const VIEW_LINKS = [
  { label: "Day", href: "/today" },
  { label: "Week", href: "/week" },
  { label: "List", href: "/tasks" },
] as const;

/**
 * The desktop header (WEB-03 §3.2): title on the left, the two actions the plan
 * puts there on the right — re-plan and capture.
 *
 * The re-plan badge reads `ask_count` from `/today.plan`, which is the count of
 * proposed changes that need a decision. With nothing proposed it runs the
 * planner and opens review mode, exactly as §3.2 describes; the run itself is
 * queued, so the click does not wait for the engine.
 */
export function Header({
  title,
  subtitle,
  pathname,
}: {
  title: string;
  subtitle?: string;
  pathname: string;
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
      <SquirclePanel radius={22}>
        <div className="flex flex-wrap items-center gap-3 px-5 py-4">
          <div className="min-w-0">
            <h1 className="truncate text-[20px] leading-6 font-semibold tracking-tight">{title}</h1>
            {subtitle && <p className="truncate text-label-sm text-muted">{subtitle}</p>}
          </div>

          <div className="ml-auto flex flex-wrap items-center gap-2">
            <nav
              aria-label="Views"
              className="hidden items-center gap-0.5 rounded-full bg-surface-2 p-1 md:flex"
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
                      "rounded-full px-3 py-1 text-label-lg font-medium transition-colors",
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
            >
              <span className="hidden md:inline">Capture</span>
            </Button>
          </div>
        </div>
      </SquirclePanel>
    </header>
  );
}
