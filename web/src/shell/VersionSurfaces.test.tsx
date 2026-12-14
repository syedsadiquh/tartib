import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { server } from "@/test/msw/server";
import { majorMinor, VersionFooter, VersionMismatchBanner } from "./VersionSurfaces";

/**
 * Version surfaces (F-07). The banner's rule is major.minor, not the whole
 * string: a patch difference is invisible to the API's behaviour, and a banner
 * that fires on every patch is one people learn to ignore.
 */

function wrap(children: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

const health = (appVersion: string, gitSha = "abc1234") =>
  http.get("/api/v1/health", () =>
    HttpResponse.json({ status: "ok", app_version: appVersion, git_sha: gitSha }),
  );

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("majorMinor", () => {
  it("keeps the first two segments", () => {
    expect(majorMinor("0.8.1")).toBe("0.8");
    expect(majorMinor("1.0.0")).toBe("1.0");
  });

  it("passes through what is not semver", () => {
    expect(majorMinor("dev")).toBe("dev");
    expect(majorMinor(undefined)).toBeNull();
  });
});

describe("VersionMismatchBanner", () => {
  it("stays hidden when web and API share a major.minor", async () => {
    vi.stubEnv("NEXT_PUBLIC_APP_VERSION", "0.6.3");
    server.use(health("0.6.0"));
    render(wrap(<VersionMismatchBanner />));

    // Wait for the answer before asserting absence: a banner that has not
    // decided yet is not the same as a banner that decided "no".
    await waitFor(() => expect(screen.queryByTestId("version-mismatch")).not.toBeInTheDocument());
  });

  it("shows when the major.minor differ", async () => {
    vi.stubEnv("NEXT_PUBLIC_APP_VERSION", "0.7.0");
    server.use(health("0.6.4"));
    render(wrap(<VersionMismatchBanner />));

    expect(await screen.findByTestId("version-mismatch")).toHaveTextContent(
      "Update in progress — reload soon",
    );
  });
});

describe("VersionFooter", () => {
  it("names both versions", async () => {
    vi.stubEnv("NEXT_PUBLIC_APP_VERSION", "0.6.0");
    server.use(health("0.6.0"));
    render(wrap(<VersionFooter />));

    expect(await screen.findByTestId("version-footer")).toBeInTheDocument();
    // The footer renders before the health answer lands ("API v…"), so the
    // assertion waits for the version rather than for the element.
    await waitFor(() =>
      expect(screen.getByTestId("version-footer")).toHaveTextContent("Tartib v0.6.0 · API v0.6.0"),
    );
  });
});
