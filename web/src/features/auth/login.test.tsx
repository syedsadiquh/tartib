import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { server } from "@/test/msw/server";
import { AddPasskeyCard } from "./AddPasskeyCard";
import { LoginForm } from "./LoginForm";

/**
 * The two ways in (WEB-05).
 *
 * The WebAuthn ceremony is mocked at the library boundary — a jsdom test cannot
 * ask for a fingerprint — so what is asserted here is the part we own: the calls
 * made, the state shown, and the navigation afterwards.
 */

const push = vi.fn();
const search = { next: "/week" };

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(`next=${encodeURIComponent(search.next)}`),
  useRouter: () => ({
    push,
    replace: push,
    prefetch: vi.fn(),
    back: vi.fn(),
    forward: vi.fn(),
    refresh: vi.fn(),
  }),
}));

const supports = { value: true };
const startAuthentication = vi.fn();
const startRegistration = vi.fn();

vi.mock("@simplewebauthn/browser", () => ({
  browserSupportsWebAuthn: () => supports.value,
  startAuthentication: (...args: unknown[]) => startAuthentication(...args),
  startRegistration: (...args: unknown[]) => startRegistration(...args),
}));

const toastError = vi.fn();
vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: (...args: unknown[]) => toastError(...args) },
}));

function wrap(children: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

beforeEach(() => {
  supports.value = true;
  push.mockClear();
  startAuthentication.mockReset();
  startRegistration.mockReset();
});

describe("LoginForm", () => {
  it("sends the magic link and then waits, without saying whether the address exists", async () => {
    let body: unknown = null;
    server.use(
      http.post("/api/v1/auth/magic-link", async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ accepted: true }, { status: 202 });
      }),
    );

    render(wrap(<LoginForm />));
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: " owner@example.com " } });
    fireEvent.click(screen.getByRole("button", { name: "Send magic link" }));

    expect(await screen.findByTestId("login-sent")).toBeInTheDocument();
    expect(body).toEqual({ email: "owner@example.com" });
    expect(screen.getByText("owner@example.com")).toBeInTheDocument();
  });

  it("shows the rate-limit message and stays on the form", async () => {
    server.use(
      http.post("/api/v1/auth/magic-link", () =>
        HttpResponse.json(
          { error: { code: "RATE_LIMITED", message: "Five links an hour is the limit." } },
          { status: 429 },
        ),
      ),
    );

    render(wrap(<LoginForm />));
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "owner@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Send magic link" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Five links an hour is the limit.");
    expect(screen.queryByTestId("login-sent")).not.toBeInTheDocument();
  });

  it("hides the passkey button when the browser cannot do WebAuthn", async () => {
    supports.value = false;
    render(wrap(<LoginForm />));

    await waitFor(() =>
      expect(screen.queryByRole("button", { name: /passkey/i })).not.toBeInTheDocument(),
    );
  });

  it("signs in with a passkey and continues to ?next=", async () => {
    startAuthentication.mockResolvedValue({ id: "cred_1", response: {} });
    server.use(
      http.post("/api/v1/auth/passkey/login/options", () =>
        HttpResponse.json({ challenge: "abc" }),
      ),
      http.post("/api/v1/auth/passkey/login/verify", () =>
        HttpResponse.json({
          email: "owner@example.com",
          display_name: "Owner",
          has_passkey: true,
          google_connected: true,
        }),
      ),
    );

    render(wrap(<LoginForm />));
    fireEvent.click(await screen.findByRole("button", { name: /Sign in with a passkey/i }));

    await waitFor(() => expect(push).toHaveBeenCalledWith("/week"));
    expect(startAuthentication).toHaveBeenCalledWith({ optionsJSON: { challenge: "abc" } });
  });

  it("treats a cancelled ceremony as nothing, not as an error", async () => {
    startAuthentication.mockRejectedValue(
      Object.assign(new Error("cancelled"), { name: "NotAllowedError" }),
    );
    server.use(
      http.post("/api/v1/auth/passkey/login/options", () =>
        HttpResponse.json({ challenge: "abc" }),
      ),
    );

    render(wrap(<LoginForm />));
    fireEvent.click(await screen.findByRole("button", { name: /Sign in with a passkey/i }));

    await waitFor(() => expect(startAuthentication).toHaveBeenCalled());
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(push).not.toHaveBeenCalled();
  });
});

describe("AddPasskeyCard", () => {
  const me = (hasPasskey: boolean) =>
    http.get("/api/v1/auth/me", () =>
      HttpResponse.json({
        email: "owner@example.com",
        display_name: "Owner",
        has_passkey: hasPasskey,
        google_connected: true,
      }),
    );

  it("stays away once the account has a passkey", async () => {
    server.use(me(true));
    render(wrap(<AddPasskeyCard />));

    await waitFor(() => expect(screen.queryByTestId("add-passkey-card")).not.toBeInTheDocument());
  });

  it("offers the card and remembers a dismissal", async () => {
    server.use(me(false));
    window.localStorage.clear();

    render(wrap(<AddPasskeyCard />));
    expect(await screen.findByTestId("add-passkey-card")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(screen.queryByTestId("add-passkey-card")).not.toBeInTheDocument();
    expect(window.localStorage.getItem("tartib.passkey-card.dismissed")).toBe("1");
  });

  it("registers the device and reports success", async () => {
    // The server's own state changes once the passkey exists; a handler that
    // keeps answering `has_passkey: false` would hide the invalidation the card
    // depends on.
    let registered = false;
    server.use(
      http.get("/api/v1/auth/me", () =>
        HttpResponse.json({
          email: "owner@example.com",
          display_name: "Owner",
          has_passkey: registered,
          google_connected: true,
        }),
      ),
      http.post("/api/v1/auth/passkey/register/options", () =>
        HttpResponse.json({ challenge: "abc", rp: { name: "Tartib" } }),
      ),
      http.post("/api/v1/auth/passkey/register/verify", () => {
        registered = true;
        return HttpResponse.json({ id: "pk_1", name: "MacIntel" }, { status: 201 });
      }),
    );
    startRegistration.mockResolvedValue({ id: "cred_1", response: {} });
    window.localStorage.clear();

    render(wrap(<AddPasskeyCard />));
    fireEvent.click(await screen.findByRole("button", { name: "Add passkey" }));

    await waitFor(() => expect(startRegistration).toHaveBeenCalled());
    await waitFor(() => expect(screen.queryByTestId("add-passkey-card")).not.toBeInTheDocument());
  });
});
