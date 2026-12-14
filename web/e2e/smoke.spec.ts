import { expect, test, type Page } from "@playwright/test";

/**
 * The shell is auth-gated (WEB-03): `AuthGate` renders a skeleton until
 * `GET /api/v1/auth/me` answers, and e2e runs no API server, so without these
 * routes the page never leaves the skeleton and `/today` has no heading.
 * Mock the reads the shell mounts with, in their generated-schema shapes;
 * the settings and version polls are non-blocking but mocking them keeps the
 * run free of proxy errors and retry noise.
 */
async function mockShellApi(page: Page): Promise<void> {
  await page.route("**/api/v1/auth/me", (route) =>
    route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        email: "owner@example.com",
        display_name: "Owner",
        has_passkey: true,
        google_connected: true,
      }),
    }),
  );
  await page.route("**/api/v1/settings", (route) =>
    route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        meta: {},
        json_schema: {},
        general: { timezone: "Asia/Kolkata", week_starts_on: 1 },
      }),
    }),
  );
  await page.route("**/api/v1/version", (route) =>
    route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        data_version: 1,
        plan_run_id: null,
        ask_count: 0,
        safe_applied_last_min: 0,
        last_plan_at: null,
        worker_ok: true,
      }),
    }),
  );
}

test("/ redirects to /today and renders the placeholder", async ({ page }) => {
  await mockShellApi(page);
  await page.goto("/");

  await expect(page).toHaveURL(/\/today$/);
  await expect(page.getByRole("heading", { name: "Today", level: 1 })).toBeVisible();
});
