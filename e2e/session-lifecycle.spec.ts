import { expect, test } from "@playwright/test";

import { open, PASSWORD, registerAndCreateOrg } from "./support/api";

test.beforeEach(async ({ request }) => {
  await request.post("http://127.0.0.1:9100/reset");
});

test("signing out of all sessions returns to login", async ({ page }) => {
  await registerAndCreateOrg(page, "logout-all");
  await open(page, "/settings/security");

  await page.getByRole("button", { name: "Sign out of all sessions" }).click();

  await expect(page).toHaveURL(/\/login(\?.*)?$/);
  await expect(page.getByText("Authentication is required.")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
  const me = await page.request.get("/api/v1/users/me");
  expect(me.status()).toBe(401);
});

test("an expired session redirects to login and returns to the original page", async ({
  page,
  context,
}) => {
  const { email } = await registerAndCreateOrg(page, "session-expiry");
  await open(page, "/documents");
  await expect(page.getByRole("button", { name: "Refresh" })).toBeVisible();

  await context.clearCookies();
  await page.getByRole("button", { name: "Refresh" }).click();

  await expect(page).toHaveURL(/\/login\?next=%2Fdocuments$/);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page).toHaveURL(/\/documents$/);
});
