import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { Combobox, NumberStepper } from "./index";

const calendars = [
  { value: "primary", label: "Primary", hint: "Google" },
  { value: "prayers", label: "Prayers", hint: "Google" },
  { value: "study", label: "Study — DBMS", hint: "Local" },
];

describe("Combobox", () => {
  it("opens the whole list on focus and reports it expanded", async () => {
    const user = userEvent.setup();
    render(<Combobox value="" onValueChange={() => {}} items={calendars} label="Calendar" />);

    const input = screen.getByRole("combobox", { name: "Calendar" });
    expect(input).toHaveAttribute("aria-expanded", "false");

    await user.click(input);
    expect(input).toHaveAttribute("aria-expanded", "true");
    expect(screen.getAllByRole("option")).toHaveLength(3);
  });

  it("filters as the user types", async () => {
    const user = userEvent.setup();
    render(<Combobox value="" onValueChange={() => {}} items={calendars} label="Calendar" />);

    await user.click(screen.getByRole("combobox"));
    await user.type(screen.getByRole("combobox"), "pray");

    expect(screen.getAllByRole("option")).toHaveLength(1);
    expect(screen.getByRole("option")).toHaveTextContent("Prayers");
  });

  it("says so when nothing matches", async () => {
    const user = userEvent.setup();
    render(
      <Combobox
        value=""
        onValueChange={() => {}}
        items={calendars}
        label="Calendar"
        emptyMessage="No calendar"
      />,
    );

    await user.type(screen.getByRole("combobox"), "zzz");
    expect(screen.queryAllByRole("option")).toHaveLength(0);
    expect(screen.getByText("No calendar")).toBeInTheDocument();
  });

  it("picks the highlighted option with the keyboard", async () => {
    const user = userEvent.setup();
    const onValueChange = vi.fn();
    render(<Combobox value="" onValueChange={onValueChange} items={calendars} label="Calendar" />);

    await user.click(screen.getByRole("combobox"));
    await user.keyboard("{ArrowDown}{Enter}");

    expect(onValueChange).toHaveBeenCalledWith("prayers");
  });

  it("closes on Escape and shows the selected label again", async () => {
    const user = userEvent.setup();
    render(<Combobox value="study" onValueChange={() => {}} items={calendars} label="Calendar" />);

    const input = screen.getByRole("combobox");
    await user.click(input);
    await user.type(input, "prim");
    expect(input).toHaveValue("prim");

    await user.keyboard("{Escape}");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    expect(input).toHaveValue("Study — DBMS");
  });

  it("marks the selected option", async () => {
    const user = userEvent.setup();
    render(
      <Combobox value="prayers" onValueChange={() => {}} items={calendars} label="Calendar" />,
    );

    await user.click(screen.getByRole("combobox"));
    expect(screen.getByRole("option", { name: /Prayers/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });
});

describe("NumberStepper", () => {
  it("steps up and down", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();

    render(<NumberStepper value={3} onChange={onChange} label="Subtasks" min={0} max={10} />);

    await user.click(screen.getByRole("button", { name: "Increase Subtasks" }));
    expect(onChange).toHaveBeenCalledWith(4);

    await user.click(screen.getByRole("button", { name: "Decrease Subtasks" }));
    expect(onChange).toHaveBeenCalledWith(2);
  });

  it("refuses to step past the bounds", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();

    render(<NumberStepper value={10} onChange={onChange} label="Subtasks" min={0} max={10} />);

    const up = screen.getByRole("button", { name: "Increase Subtasks" });
    expect(up).toBeDisabled();
    await user.click(up);
    expect(onChange).not.toHaveBeenCalled();
  });

  it("clamps a typed value, and steps on the grid when tapped", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();

    // A controlled stepper only behaves like the real thing when the value it
    // is given comes back from state; a bare mock would let the DOM drift from
    // the prop and the test would be measuring jsdom, not the component.
    function Harness() {
      const [value, setValue] = useState(10);
      return (
        <NumberStepper
          value={value}
          onChange={(next) => {
            setValue(next);
            onChange(next);
          }}
          label="Buffer"
          min={0}
          max={60}
          step={5}
        />
      );
    }

    render(<Harness />);
    const input = screen.getByTestId("number-input");

    // Typing is not snapped: "12" must survive the keystrokes that spell it.
    await user.clear(input);
    await user.type(input, "12");
    expect(onChange).toHaveBeenLastCalledWith(12);
    expect(input).toHaveValue(12);

    // Out of range is clamped, not accepted.
    await user.clear(input);
    await user.type(input, "999");
    expect(onChange).toHaveBeenLastCalledWith(60);
    expect(input).toHaveValue(60);

    // Tapping lands on the grid: 60 is the top, so step down twice.
    await user.click(screen.getByRole("button", { name: "Decrease Buffer" }));
    expect(onChange).toHaveBeenLastCalledWith(55);
  });
});
