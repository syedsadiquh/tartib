import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { DateInput, TimeInput } from "./index";

describe("TimeInput", () => {
  it("nudges by the slot granularity it was given, not a built-in one", async () => {
    const user = userEvent.setup();
    const onValueChange = vi.fn();

    render(
      <TimeInput value="21:05" onValueChange={onValueChange} label="Bedtime" stepMinutes={5} />,
    );

    await user.click(screen.getByRole("button", { name: "Increase Bedtime" }));
    expect(onValueChange).toHaveBeenLastCalledWith("21:10");

    await user.click(screen.getByRole("button", { name: "Decrease Bedtime" }));
    expect(onValueChange).toHaveBeenLastCalledWith("21:00");
  });

  it("uses a different step when settings say so", async () => {
    const user = userEvent.setup();
    const onValueChange = vi.fn();

    render(
      <TimeInput value="09:00" onValueChange={onValueChange} label="Study" stepMinutes={15} />,
    );

    await user.click(screen.getByRole("button", { name: "Increase Study" }));
    expect(onValueChange).toHaveBeenLastCalledWith("09:15");
  });

  it("wraps past midnight instead of overflowing to 24:00", async () => {
    const user = userEvent.setup();
    const onValueChange = vi.fn();

    render(
      <TimeInput value="23:55" onValueChange={onValueChange} label="Bedtime" stepMinutes={5} />,
    );

    await user.click(screen.getByRole("button", { name: "Increase Bedtime" }));
    expect(onValueChange).toHaveBeenLastCalledWith("00:00");
  });

  it("wraps backwards past midnight", async () => {
    const user = userEvent.setup();
    const onValueChange = vi.fn();

    render(<TimeInput value="00:00" onValueChange={onValueChange} label="Fajr" stepMinutes={5} />);

    await user.click(screen.getByRole("button", { name: "Decrease Fajr" }));
    expect(onValueChange).toHaveBeenLastCalledWith("23:55");
  });

  it("steps from the keyboard", async () => {
    const user = userEvent.setup();
    const onValueChange = vi.fn();

    render(<TimeInput value="13:00" onValueChange={onValueChange} label="Asr" stepMinutes={10} />);

    const input = screen.getByTestId("time-input");
    await user.click(input);
    await user.keyboard("{ArrowUp}");
    expect(onValueChange).toHaveBeenLastCalledWith("13:10");
  });

  it("normalises what was typed into HH:MM", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();

    // Controlled: the committed value has to come back as the prop, otherwise
    // the input keeps showing the draft and the test measures the mock.
    function Harness() {
      const [value, setValue] = useState("21:05");
      return (
        <TimeInput
          value={value}
          onValueChange={(next) => {
            setValue(next);
            onChange(next);
          }}
          label="Bedtime"
          stepMinutes={5}
        />
      );
    }

    render(<Harness />);
    const input = screen.getByTestId("time-input");
    await user.clear(input);
    await user.type(input, "9:30");
    await user.tab();

    expect(onChange).toHaveBeenLastCalledWith("09:30");
    expect(input).toHaveValue("09:30");
  });

  it("reverts a draft that is not a time at all", async () => {
    const user = userEvent.setup();
    const onValueChange = vi.fn();

    render(
      <TimeInput value="21:05" onValueChange={onValueChange} label="Bedtime" stepMinutes={5} />,
    );

    const input = screen.getByTestId("time-input");
    await user.clear(input);
    await user.type(input, "99:99");
    await user.tab();

    expect(onValueChange).not.toHaveBeenCalled();
    expect(input).toHaveValue("21:05");
  });
});

describe("DateInput", () => {
  it("reports the picked day as an ISO date", () => {
    const onChange = vi.fn();

    function Harness() {
      const [value, setValue] = useState("2026-12-14");
      return (
        <DateInput
          value={value}
          onValueChange={(next) => {
            setValue(next);
            onChange(next);
          }}
          label="Plan for"
        />
      );
    }

    render(<Harness />);
    const input = screen.getByTestId("date-input");

    // A date input has segment fields, so typing it digit by digit exercises
    // the browser's masking rather than our handler; set it as the picker does.
    fireEvent.change(input, { target: { value: "2026-12-20" } });

    expect(onChange).toHaveBeenLastCalledWith("2026-12-20");
    expect(input).toHaveValue("2026-12-20");
  });

  it("passes the bounds through to the platform input", () => {
    render(
      <DateInput
        value="2026-12-14"
        onValueChange={() => {}}
        label="Plan for"
        min="2026-12-01"
        max="2026-12-31"
      />,
    );

    const input = screen.getByLabelText("Plan for");
    expect(input).toHaveAttribute("min", "2026-12-01");
    expect(input).toHaveAttribute("max", "2026-12-31");
    expect(input).toHaveAttribute("type", "date");
  });
});
