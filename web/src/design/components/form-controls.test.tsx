import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { Checkbox, Select, Switch } from "./index";

/**
 * The form controls are the ones that get wired up wrong without anyone
 * noticing: a switch with no accessible name, a checkbox that reports the wrong
 * state for a partly-ticked group, a select that cannot be driven by keyboard.
 */

describe("Switch", () => {
  it("is a switch with a name, and toggles from its label", async () => {
    const user = userEvent.setup();
    const onCheckedChange = vi.fn();

    render(
      <Switch
        checked={false}
        onCheckedChange={onCheckedChange}
        label="Auto-approve safe moves"
        description="Only changes that do not move a prayer."
      />,
    );

    const control = screen.getByRole("switch", { name: "Auto-approve safe moves" });
    expect(control).toHaveAttribute("aria-checked", "false");

    await user.click(screen.getByText("Auto-approve safe moves"));
    expect(onCheckedChange).toHaveBeenCalledWith(true);
  });

  it("reports its checked state", () => {
    render(<Switch checked onCheckedChange={() => {}} label="Push notifications" />);
    expect(screen.getByRole("switch")).toHaveAttribute("aria-checked", "true");
  });

  it("cannot be toggled while disabled", async () => {
    const user = userEvent.setup();
    const onCheckedChange = vi.fn();

    render(
      <Switch checked={false} onCheckedChange={onCheckedChange} label="Offline mode" disabled />,
    );

    await user.click(screen.getByRole("switch"));
    expect(onCheckedChange).not.toHaveBeenCalled();
  });
});

describe("Checkbox", () => {
  it("toggles and reports a boolean, not the Radix sentinel", async () => {
    const user = userEvent.setup();
    const onCheckedChange = vi.fn();

    render(<Checkbox checked={false} onCheckedChange={onCheckedChange} label="Revise DBMS" />);

    await user.click(screen.getByRole("checkbox", { name: "Revise DBMS" }));
    expect(onCheckedChange).toHaveBeenCalledWith(true);
  });

  it("reports a partly-ticked group as mixed", () => {
    render(<Checkbox checked="indeterminate" onCheckedChange={() => {}} label="All subtasks" />);

    expect(screen.getByRole("checkbox", { name: "All subtasks" })).toHaveAttribute(
      "aria-checked",
      "mixed",
    );
  });
});

describe("Select", () => {
  const items = [
    { value: "asia-kolkata", label: "Asia/Kolkata" },
    { value: "europe-london", label: "Europe/London" },
    { value: "utc", label: "UTC" },
  ];

  it("shows the selected label, not the value", () => {
    render(<Select value="asia-kolkata" onValueChange={() => {}} items={items} label="Timezone" />);

    expect(screen.getByRole("combobox", { name: "Timezone" })).toHaveTextContent("Asia/Kolkata");
  });

  it("opens and selects with the keyboard", async () => {
    const user = userEvent.setup();
    const onValueChange = vi.fn();

    render(
      <Select value="asia-kolkata" onValueChange={onValueChange} items={items} label="Timezone" />,
    );

    const trigger = screen.getByRole("combobox", { name: "Timezone" });
    trigger.focus();
    await user.keyboard("{Enter}");
    await screen.findByTestId("select-content");

    await user.keyboard("{ArrowDown}{Enter}");
    expect(onValueChange).toHaveBeenCalledWith("europe-london");
  });

  it("shows the placeholder when nothing is chosen", () => {
    render(
      <Select
        value=""
        onValueChange={() => {}}
        items={items}
        label="Calendar"
        placeholder="Pick a calendar"
      />,
    );

    expect(screen.getByRole("combobox")).toHaveTextContent("Pick a calendar");
  });

  it("does not offer a disabled option", async () => {
    const user = userEvent.setup();
    const onValueChange = vi.fn();

    render(
      <Select
        value="asia-kolkata"
        onValueChange={onValueChange}
        items={[...items, { value: "archived", label: "Archived", disabled: true }]}
        label="Timezone"
      />,
    );

    screen.getByRole("combobox", { name: "Timezone" }).focus();
    await user.keyboard("{Enter}");
    await screen.findByTestId("select-content");

    // Walk past the two live options; the disabled one is never selectable.
    await user.keyboard("{ArrowDown}{ArrowDown}{Enter}");
    await waitFor(() => expect(onValueChange).not.toHaveBeenCalledWith("archived"));
  });
});
