import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import {
  Button,
  ContextMenu,
  ContextMenuItem,
  DropdownMenu,
  DropdownMenuItem,
  DropdownMenuSeparator,
  Popover,
} from "./index";

/**
 * Menus are keyboard-first in this app (§0.1): the palette teaches shortcuts, so
 * a menu that only works with a mouse is a regression, not a gap. These tests
 * press keys rather than only clicking.
 */

describe("Popover", () => {
  it("opens from its trigger and closes on Esc, restoring focus", async () => {
    const user = userEvent.setup();
    render(
      <Popover trigger={<Button variant="secondary">Why?</Button>}>
        <p>Because the meeting is fixed.</p>
      </Popover>,
    );

    const trigger = screen.getByRole("button", { name: "Why?" });
    await user.click(trigger);

    expect(await screen.findByTestId("popover")).toHaveTextContent("the meeting is fixed");
    expect(trigger).toHaveAttribute("aria-expanded", "true");

    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByTestId("popover")).not.toBeInTheDocument());
    await waitFor(() => expect(trigger).toHaveFocus());
  });
});

describe("DropdownMenu", () => {
  it("lists items with their shortcuts and runs the chosen one", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();

    render(
      <DropdownMenu trigger={<Button variant="ghost">More</Button>}>
        <DropdownMenuItem label="Skip today" shortcut="↵" onSelect={onSelect} />
        <DropdownMenuSeparator />
        <DropdownMenuItem label="Delete" destructive onSelect={() => {}} />
      </DropdownMenu>,
    );

    await user.click(screen.getByRole("button", { name: "More" }));

    const menu = await screen.findByTestId("dropdown-menu");
    expect(menu).toHaveTextContent("Skip today");
    expect(menu).toHaveTextContent("↵");

    await user.click(screen.getByRole("menuitem", { name: /skip today/i }));
    expect(onSelect).toHaveBeenCalledOnce();
  });

  it("is operable from the keyboard alone", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();

    render(
      <DropdownMenu trigger={<Button variant="ghost">More</Button>}>
        <DropdownMenuItem label="Defer to tomorrow" onSelect={onSelect} />
      </DropdownMenu>,
    );

    const trigger = screen.getByRole("button", { name: "More" });
    trigger.focus();
    await user.keyboard("{Enter}");
    await screen.findByTestId("dropdown-menu");

    // Radix highlights the first item on open, so Enter runs it.
    await user.keyboard("{Enter}");
    expect(onSelect).toHaveBeenCalledOnce();
  });

  it("does not run a disabled item", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();

    render(
      <DropdownMenu trigger={<Button variant="ghost">More</Button>}>
        <DropdownMenuItem label="Move Dhuhr" disabled onSelect={onSelect} />
      </DropdownMenu>,
    );

    await user.click(screen.getByRole("button", { name: "More" }));
    const item = await screen.findByRole("menuitem", { name: /move dhuhr/i });
    expect(item).toHaveAttribute("data-disabled");

    await user.click(item);
    expect(onSelect).not.toHaveBeenCalled();
  });
});

describe("ContextMenu", () => {
  it("opens on right-click and runs the chosen action", async () => {
    const onSelect = vi.fn();

    render(
      <ContextMenu trigger={<div>DBMS revision block</div>}>
        <ContextMenuItem label="Pin" onSelect={onSelect} />
      </ContextMenu>,
    );

    fireEvent.contextMenu(screen.getByText("DBMS revision block"), { clientX: 40, clientY: 40 });

    const item = await screen.findByRole("menuitem", { name: "Pin" });
    fireEvent.click(item);
    expect(onSelect).toHaveBeenCalledOnce();
  });
});
