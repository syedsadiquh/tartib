import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Block } from "./BlockCard";
import { BlockCard } from "./BlockCard";
import { Timeline } from "./Timeline";

const TZ = "Asia/Kolkata";

function block(overrides: Partial<Block> = {}): Block {
  return {
    id: "00000000-0000-0000-0000-000000000001",
    kind: "task_chunk",
    title: "W2D5 Vulnerability scanning",
    start: "2026-11-22T09:41:00+05:30",
    end: "2026-11-22T12:00:00+05:30",
    minutes: 139,
    ref_type: "task",
    ref_id: "00000000-0000-0000-0000-000000000002",
    calendar_color: "#039be5",
    effort_key: null,
    priority_key: "high",
    state: "scheduled",
    pinned: true,
    compressed_from: null,
    chunk_index: 1,
    chunk_count: 2,
    overflow: false,
    why: ["High priority"],
    is_ai: false,
    is_auto: false,
    subtitle: "",
    rule: null,
    ...overrides,
  };
}

describe("BlockCard", () => {
  it("renders title, kind label, time range and the pin badge", () => {
    render(<BlockCard block={block()} timeZone={TZ} />);

    expect(screen.getByText("W2D5 Vulnerability scanning")).toBeInTheDocument();
    expect(screen.getByText(/Task/)).toBeInTheDocument();
    expect(screen.getByText(/09:41–12:00/)).toBeInTheDocument();
    expect(screen.getByText(/pinned/)).toBeInTheDocument();
  });

  it("shows AI/AUTO markers and a FLAG from the block's own fields", () => {
    render(
      <BlockCard
        block={block({ pinned: false, is_ai: true, is_auto: true, overflow: true })}
        timeZone={TZ}
      />,
    );

    expect(screen.getByTestId("marker-ai")).toBeInTheDocument();
    expect(screen.getByTestId("marker-auto")).toBeInTheDocument();
    expect(screen.getByText("FLAGGED")).toBeInTheDocument();
  });
});

describe("Timeline", () => {
  it("positions blocks by time and draws the now line inside the range", () => {
    render(
      <Timeline
        blocks={[
          block(),
          block({
            id: "00000000-0000-0000-0000-000000000003",
            kind: "prayer",
            title: "Dhuhr",
            start: "2026-11-22T12:20:00+05:30",
            end: "2026-11-22T12:50:00+05:30",
            pinned: false,
          }),
        ]}
        timeZone={TZ}
        now={new Date("2026-11-22T10:00:00+05:30")}
      />,
    );

    expect(screen.getByTestId("timeline")).toBeInTheDocument();
    expect(screen.getByTestId("now-line")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Dhuhr · 12:20/ })).toBeInTheDocument();
  });

  it("omits the now line outside the rendered range", () => {
    render(
      <Timeline blocks={[block()]} timeZone={TZ} now={new Date("2026-11-23T10:00:00+05:30")} />,
    );

    expect(screen.queryByTestId("now-line")).not.toBeInTheDocument();
  });
});
