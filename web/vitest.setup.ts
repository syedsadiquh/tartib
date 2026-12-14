import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterAll, afterEach, beforeAll } from "vitest";
import { server } from "@/test/msw/server";

/**
 * Every test gets a real network boundary: MSW serves `/api/*` from the
 * handlers below, and an unmocked request fails the test instead of hanging
 * on a socket.
 */
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
afterEach(() => {
  cleanup();
  server.resetHandlers();
});
afterAll(() => server.close());

/*
 * jsdom implements neither of these, and Radix's listbox reaches for both:
 * `scrollIntoView` when it moves the highlight, and pointer capture when a
 * trigger is pressed. Without them a Select test fails with a TypeError from
 * inside the library rather than an assertion about our component.
 */
if (!Element.prototype.scrollIntoView) {
  Element.prototype.scrollIntoView = () => {};
}
if (!Element.prototype.hasPointerCapture) {
  Element.prototype.hasPointerCapture = () => false;
  Element.prototype.releasePointerCapture = () => {};
  Element.prototype.setPointerCapture = () => {};
}

/*
 * cmdk measures its list with `ResizeObserver` to keep the selected row in view;
 * jsdom has none, and the failure is a `ReferenceError` from inside the library
 * rather than an assertion about our component.
 */
if (!globalThis.ResizeObserver) {
  globalThis.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
}
