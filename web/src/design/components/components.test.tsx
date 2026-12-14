import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { Badge, Button, IconButton, MarkerAI, MarkerAuto } from "./index";

/**
 * Behaviour, not appearance. The test the plan names for this package —
 * "Button loading disables" — is first, and the rest pin the states that are
 * easy to ship broken: an icon button with no accessible name, a marker that
 * hides the token it was built from.
 */

const TZ = "Asia/Kolkata";

describe("Button", () => {
  it("is disabled while loading and keeps its accessible name", () => {
    render(<Button loading>Save plan</Button>);

    const button = screen.getByRole("button", { name: /save plan/i });
    expect(button).toBeDisabled();
    expect(button).toHaveAttribute("aria-busy", "true");
  });

  it("ignores clicks while loading", async () => {
    const onClick = vi.fn();
    render(
      <Button loading onClick={onClick}>
        Apply
      </Button>,
    );

    await userEvent.click(screen.getByRole("button", { name: /apply/i }));
    expect(onClick).not.toHaveBeenCalled();
  });

  it("defaults to type=button so a form is never submitted by accident", () => {
    render(<Button>Close</Button>);
    expect(screen.getByRole("button")).toHaveAttribute("type", "button");
  });
});

describe("IconButton", () => {
  it("exposes the required label as its accessible name", () => {
    render(
      <IconButton aria-label="Close sheet">
        <span aria-hidden>×</span>
      </IconButton>,
    );

    expect(screen.getByRole("button", { name: "Close sheet" })).toBeInTheDocument();
  });
});

describe("Badge", () => {
  it("names its tone rather than relying on colour", () => {
    render(<Badge tone="high" />);
    expect(screen.getByTestId("badge")).toHaveTextContent("HIGH");
  });

  it("renders a count shape", () => {
    render(<Badge count={3} />);
    expect(screen.getByTestId("badge-count")).toHaveTextContent("3");
  });
});

describe("attribution markers", () => {
  it("carry the token and time in their accessible name", () => {
    render(<MarkerAI tokenName="plan.overload_flag" at="2026-11-22T07:50:00Z" timeZone={TZ} />);

    const marker = screen.getByTestId("marker-ai");
    expect(marker).toHaveTextContent("AI");
    expect(marker).toHaveAccessibleName(/plan\.overload_flag/);
    expect(marker).toHaveAccessibleName(/13:20/);
  });

  it("distinguish the automatic rule from the agent", () => {
    render(<MarkerAuto tokenName="prayer.window" at="2026-11-22T07:50:00Z" timeZone={TZ} />);
    expect(screen.getByTestId("marker-auto")).toHaveTextContent("AUTO");
  });
});
