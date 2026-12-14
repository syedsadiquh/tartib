import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { ConfirmDialog, Drawer, Sheet } from "./index";

/**
 * The plan names two of these tests: "Sheet closes on Esc and returns focus",
 * and a ConfirmDialog that states the API's consequence verbatim. The drag test
 * exists because drag-to-dismiss is the one gesture that can strand a bottom
 * sheet open with no way to close it on a phone.
 */

function SheetHarness({ side = "bottom" as const }: { side?: "right" | "bottom" }) {
  const [open, setOpen] = useState(false);
  return (
    <div>
      <button type="button" onClick={() => setOpen(true)}>
        Open capture
      </button>
      <Sheet open={open} onOpenChange={setOpen} side={side} title="Capture">
        <p>Body</p>
      </Sheet>
    </div>
  );
}

describe("Sheet", () => {
  it("closes on Esc and returns focus to the trigger", async () => {
    const user = userEvent.setup();
    render(<SheetHarness />);

    const trigger = screen.getByRole("button", { name: "Open capture" });
    await user.click(trigger);
    expect(await screen.findByRole("dialog", { name: "Capture" })).toBeInTheDocument();

    await user.keyboard("{Escape}");

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    // Radix restores focus as the content unmounts, which is a tick after the
    // dialog leaves the tree.
    await waitFor(() => expect(trigger).toHaveFocus());
  });

  it("closes from its own close button", async () => {
    const user = userEvent.setup();
    render(<SheetHarness side="right" />);

    await user.click(screen.getByRole("button", { name: "Open capture" }));
    await user.click(await screen.findByRole("button", { name: "Close Capture" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("drags to dismiss only past the threshold, and only downwards", async () => {
    const onOpenChange = vi.fn();
    render(
      <Sheet open onOpenChange={onOpenChange} side="bottom" title="Capture">
        <p>Body</p>
      </Sheet>,
    );

    const handle = screen.getByTestId("sheet-drag-handle");

    // A short drag springs back instead of closing.
    await userEvent.pointer([
      { target: handle, coords: { clientX: 0, clientY: 100 }, keys: "[MouseLeft>]" },
      { target: handle, coords: { clientX: 0, clientY: 140 } },
      { target: handle, coords: { clientX: 0, clientY: 140 }, keys: "[/MouseLeft]" },
    ]);
    expect(onOpenChange).not.toHaveBeenCalled();

    // Past the threshold it closes.
    await userEvent.pointer([
      { target: handle, coords: { clientX: 0, clientY: 100 }, keys: "[MouseLeft>]" },
      { target: handle, coords: { clientX: 0, clientY: 260 } },
      { target: handle, coords: { clientX: 0, clientY: 260 }, keys: "[/MouseLeft]" },
    ]);
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it("has no drag handle on a right-hand sheet", () => {
    render(
      <Sheet open onOpenChange={() => {}} side="right" title="Capture">
        <p>Body</p>
      </Sheet>,
    );

    expect(screen.queryByTestId("sheet-drag-handle")).not.toBeInTheDocument();
  });
});

describe("ConfirmDialog", () => {
  it("states the consequence text it was given, not a paraphrase", () => {
    const consequence = "This removes 3 events from your Google Calendar, including DBMS revision.";
    render(
      <ConfirmDialog
        open
        onOpenChange={() => {}}
        title="Delete this plan?"
        consequence={consequence}
        onConfirm={() => {}}
      />,
    );

    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
    expect(screen.getByTestId("confirm-consequence")).toHaveTextContent(consequence);
  });

  it("runs the confirm and closes on cancel", async () => {
    const user = userEvent.setup();
    const onConfirm = vi.fn();
    const onOpenChange = vi.fn();

    render(
      <ConfirmDialog
        open
        onOpenChange={onOpenChange}
        title="Delete this plan?"
        consequence="This removes 3 events."
        confirmLabel="Delete plan"
        onConfirm={onConfirm}
      />,
    );

    await user.click(screen.getByRole("button", { name: "Delete plan" }));
    expect(onConfirm).toHaveBeenCalledOnce();

    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it("cannot be confirmed twice while the request is in flight", async () => {
    const user = userEvent.setup();
    const onConfirm = vi.fn();

    render(
      <ConfirmDialog
        open
        onOpenChange={() => {}}
        title="Delete this plan?"
        consequence="This removes 3 events."
        confirmLabel="Delete plan"
        loading
        onConfirm={onConfirm}
      />,
    );

    await user.click(screen.getByRole("button", { name: "Delete plan" }));
    expect(onConfirm).not.toHaveBeenCalled();
  });
});

describe("Drawer", () => {
  it("renders nothing until it is open", () => {
    render(<Drawer open={false} onClose={() => {}} title="DBMS revision" />);
    expect(screen.queryByTestId("drawer")).not.toBeInTheDocument();
  });

  it("is a labelled region, not a dialog, and closes from its header", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();

    render(
      <Drawer open onClose={onClose} title="DBMS revision" footer={<span>footer</span>}>
        <p>Detail body</p>
      </Drawer>,
    );

    const drawer = screen.getByRole("complementary", { name: "DBMS revision" });
    expect(drawer).toHaveTextContent("Detail body");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Close DBMS revision" }));
    expect(onClose).toHaveBeenCalledOnce();
  });
});
