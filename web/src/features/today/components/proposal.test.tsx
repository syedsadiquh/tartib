import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import {
  ProposalGhost,
  ProposalToggle,
  ghostInterval,
  originalInterval,
  useProposalOverlay,
  type Proposal,
} from "./ProposalGhost";
import { Timeline } from "./Timeline";
import type { Block } from "./BlockCard";

const TZ = "Asia/Kolkata";

function proposal(overrides: Partial<Proposal> = {}): Proposal {
  return {
    change_id: "c1",
    kind: "move",
    classification: "ask",
    title: "W2D5 Vulnerability scanning",
    ref_type: "task",
    ref_id: "t1",
    task_id: "t1",
    block_kind: "task_chunk",
    calendar_color: "#039be5",
    from_interval: { start: "2026-11-22T09:41:00+05:30", end: "2026-11-22T12:00:00+05:30" },
    to_interval: { start: "2026-11-22T10:41:00+05:30", end: "2026-11-22T13:00:00+05:30" },
    rule: "plan.move",
    reason: "Priority",
    why: ["High priority"],
    requires: [],
    actions: [],
    ...overrides,
  } as Proposal;
}

describe("ProposalGhost", () => {
  it("renders the ghost at the target interval with its change tag", () => {
    render(<ProposalGhost proposal={proposal()} timeZone={TZ} />);
    expect(screen.getByText("W2D5 Vulnerability scanning")).toBeInTheDocument();
    expect(screen.getByText(/MOVED · 10:41–13:00/)).toBeInTheDocument();
  });

  it("renders the faded original for a move and struck-through for a delete", () => {
    const { rerender } = render(<ProposalGhost proposal={proposal()} timeZone={TZ} faded />);
    expect(screen.getByText(/MOVED · 09:41–12:00/)).toBeInTheDocument();
    rerender(<ProposalGhost proposal={proposal({ kind: "delete" })} timeZone={TZ} faded />);
    expect(screen.getByText(/DELETE · 09:41–12:00/)).toBeInTheDocument();
    expect(screen.getByText("W2D5 Vulnerability scanning").className).toContain("line-through");
  });

  it("interval helpers: create has no original, delete ghosts at its from interval", () => {
    expect(originalInterval(proposal({ kind: "create" }))).toBeNull();
    expect(ghostInterval(proposal({ kind: "delete", to_interval: null }))).toEqual({
      start: "2026-11-22T09:41:00+05:30",
      end: "2026-11-22T12:00:00+05:30",
    });
  });

  it("toggle persists the overlay choice to localStorage", () => {
    window.localStorage.clear();
    function Harness() {
      const [on, toggle] = useProposalOverlay();
      return <ProposalToggle on={on} onToggle={toggle} />;
    }
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: /Proposals/ }));
    expect(window.localStorage.getItem("tartib:proposals-overlay")).toBe("off");
    expect(screen.getByRole("button", { name: /Proposals/ })).toHaveAttribute(
      "aria-pressed",
      "false",
    );
  });
});

describe("Timeline proposals", () => {
  it("draws both the faded original and the ghost", () => {
    const block: Block = {
      id: "b1",
      kind: "task_chunk",
      title: "Existing",
      start: "2026-11-22T08:00:00+05:30",
      end: "2026-11-22T09:00:00+05:30",
      minutes: 60,
      ref_type: "task",
      ref_id: "t0",
      calendar_color: "#039be5",
      effort_key: null,
      priority_key: null,
      state: "scheduled",
      pinned: false,
      compressed_from: null,
      chunk_index: 1,
      chunk_count: 1,
      overflow: false,
      why: [],
      is_ai: false,
      is_auto: false,
      subtitle: "",
      rule: null,
    };
    render(<Timeline blocks={[block]} timeZone={TZ} proposals={[proposal()]} />);
    expect(screen.getAllByTestId("proposal-ghost")).toHaveLength(2);
  });
});
