import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import {
  Button,
  Card,
  Duration,
  EmptyState,
  ErrorState,
  Kbd,
  Section,
  Skeleton,
  Stat,
  formatDuration,
} from "./index";

/**
 * The formatting rule the sheet states once and every screen would otherwise
 * re-derive (durations), plus the loading/empty/error states — a retry that does
 * nothing and a skeleton a screen reader reads out loud are both easy to ship.
 */

describe("formatDuration", () => {
  it.each([
    [0, "0m"],
    [45, "45m"],
    [60, "1h"],
    [105, "1h 45m"],
    [600, "10h"],
  ])("formats %i minutes as %s", (minutes, expected) => {
    expect(formatDuration(minutes)).toBe(expected);
  });

  it("drops the separator when compact", () => {
    expect(formatDuration(105, { compact: true })).toBe("1h45");
    expect(formatDuration(60, { compact: true })).toBe("1h");
  });

  it("clamps a bad value instead of rendering a negative duration", () => {
    expect(formatDuration(-5)).toBe("0m");
    expect(formatDuration(Number.NaN)).toBe("0m");
  });

  it("renders through the component", () => {
    render(<Duration minutes={105} />);
    expect(screen.getByTestId("duration")).toHaveTextContent("1h 45m");
  });
});

describe("surfaces", () => {
  it("render their title, value and children", () => {
    render(
      <>
        <Card title="Today">body</Card>
        <Section title="Next up">section body</Section>
        <Stat label="Focus" value="3h 20m" hint="of 4h" />
      </>,
    );

    expect(screen.getByTestId("card")).toHaveTextContent("body");
    expect(screen.getByRole("heading", { name: "Next up" })).toBeInTheDocument();
    expect(screen.getByTestId("stat")).toHaveTextContent("3h 20m");
  });
});

describe("Skeleton", () => {
  it("is hidden from assistive tech — it is a picture of loading, not content", () => {
    render(<Skeleton lines={3} />);
    expect(screen.getByTestId("skeleton")).toHaveAttribute("aria-hidden", "true");
  });
});

describe("EmptyState", () => {
  it("teaches what to do next", () => {
    render(
      <EmptyState
        title="Nothing scheduled yet"
        body="Add one task."
        action={<Button>Add task</Button>}
      />,
    );

    expect(screen.getByTestId("empty-state")).toHaveTextContent("Nothing scheduled yet");
    expect(screen.getByRole("button", { name: "Add task" })).toBeInTheDocument();
  });
});

describe("ErrorState", () => {
  it("announces itself and offers a retry that works", async () => {
    const onRetry = vi.fn();
    render(<ErrorState message="The plan could not be loaded." onRetry={onRetry} />);

    expect(screen.getByRole("alert")).toHaveTextContent("The plan could not be loaded.");
    await userEvent.click(screen.getByRole("button", { name: /try again/i }));
    expect(onRetry).toHaveBeenCalledOnce();
  });

  it("omits the retry when the caller has nothing to retry", () => {
    render(<ErrorState message="Offline." />);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });
});

describe("Kbd", () => {
  it("renders a real kbd element", () => {
    render(<Kbd>⌘K</Kbd>);
    expect(screen.getByTestId("kbd").tagName).toBe("KBD");
  });
});
