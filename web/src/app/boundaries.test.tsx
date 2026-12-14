import { render, screen, waitFor } from "@testing-library/react";
import { fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import AppError from "./(app)/error";
import NotFound from "./not-found";
import { OfflineBanner } from "@/shell/OfflineBanner";

/**
 * The four failure surfaces of WEB-07.
 *
 * The boundary is tested by calling it the way Next does (`error` + `reset`),
 * the offline banner by driving `navigator.onLine` and the two window events —
 * the browser's actual signals, not a prop we invented.
 */

function setOnline(value: boolean) {
  Object.defineProperty(window.navigator, "onLine", { value, configurable: true });
}

describe("AppError", () => {
  it("offers a retry that re-renders the segment", async () => {
    const reset = vi.fn();
    render(<AppError error={new Error("boom")} reset={reset} />);

    expect(screen.getByTestId("app-error")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /try again|retry/i }));
    expect(reset).toHaveBeenCalledTimes(1);
  });

  it("shows the digest so a report can be matched to a server log", () => {
    const error = Object.assign(new Error("boom"), { digest: "abc123" });
    render(<AppError error={error} reset={() => {}} />);
    expect(screen.getByText(/abc123/)).toBeInTheDocument();
  });
});

describe("NotFound", () => {
  it("points at Today", () => {
    render(<NotFound />);
    expect(screen.getByTestId("not-found")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Go to Today" })).toHaveAttribute("href", "/today");
  });
});

describe("OfflineBanner", () => {
  it("stays out of the way while the browser is online", () => {
    setOnline(true);
    render(<OfflineBanner />);
    expect(screen.queryByTestId("offline-banner")).not.toBeInTheDocument();
  });

  it("appears on the offline event and leaves on online", async () => {
    setOnline(true);
    render(<OfflineBanner />);
    expect(screen.queryByTestId("offline-banner")).not.toBeInTheDocument();

    setOnline(false);
    fireEvent(window, new Event("offline"));
    expect(await screen.findByTestId("offline-banner")).toBeInTheDocument();

    setOnline(true);
    fireEvent(window, new Event("online"));
    await waitFor(() => expect(screen.queryByTestId("offline-banner")).not.toBeInTheDocument());
  });

  it("reads the current state on mount, not just later events", () => {
    setOnline(false);
    render(<OfflineBanner />);
    expect(screen.getByTestId("offline-banner")).toBeInTheDocument();
    setOnline(true);
  });
});
