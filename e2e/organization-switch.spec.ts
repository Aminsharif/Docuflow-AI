import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import path from "node:path";

import {
  createOrgViaApi,
  open,
  registerViaApi,
  uniqueEmail,
  uploadInvoice,
} from "./support/api";

const CLEAN_PDF = path.join(process.cwd(), "e2e/fixtures/clean-invoice.pdf");

test.beforeEach(async ({ request }) => {
  await request.post("http://127.0.0.1:9100/reset");
});

async function registerWithTwoOrganizations(page: Page, prefix: string) {
  const tag = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
  await registerViaApi(page, uniqueEmail(prefix), `${prefix} User`);
  const alpha = await createOrgViaApi(page, `${prefix} Alpha ${tag}`, "USD");
  const beta = await createOrgViaApi(page, `${prefix} Beta ${tag}`, "EUR");
  return { alpha, beta };
}

async function switchOrganization(page: Page, organizationId: string) {
  const switcher = page.locator("#organization-switcher");
  await switcher.selectOption(organizationId);
  await expect(switcher).toHaveValue(organizationId);
}

async function organizationDetails(page: Page, organizationId: string) {
  const response = await page.request.get(
    `/api/v1/organizations/${organizationId}`,
  );
  expect(response.ok()).toBeTruthy();
  return (await response.json()) as {
    name: string;
    default_currency: string;
  };
}

test("switching organizations clears the queued uploads", async ({ page }) => {
  const { alpha, beta } = await registerWithTwoOrganizations(
    page,
    "orgswitch-upload",
  );
  await open(page, "/documents");
  await switchOrganization(page, alpha.id);
  await expect(page.getByRole("heading", { name: alpha.name })).toBeVisible();

  const filename = "queued-for-alpha.pdf";
  await page.getByLabel("Invoice files").setInputFiles({
    name: filename,
    mimeType: "application/pdf",
    buffer: readFileSync(CLEAN_PDF),
  });
  await expect(page.getByText(filename)).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Upload 1", exact: true }),
  ).toBeEnabled();

  await switchOrganization(page, beta.id);
  await expect(page.getByRole("heading", { name: beta.name })).toBeVisible();
  await expect(page.getByText(filename)).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Upload 1", exact: true }),
  ).toHaveCount(0);
});

test("organization settings reload values after a switch", async ({ page }) => {
  const { alpha, beta } = await registerWithTwoOrganizations(
    page,
    "orgswitch-settings",
  );
  await open(page, "/settings/organization");

  const name = page.getByLabel("Name", { exact: true });
  const currency = page.getByLabel("Default currency", { exact: true });
  await expect(name).toHaveValue(beta.name);
  await expect(currency).toHaveValue("EUR");

  await switchOrganization(page, alpha.id);
  await expect(name).toHaveValue(alpha.name);
  await expect(currency).toHaveValue("USD");
  await name.fill("Unsaved Alpha edit");

  await switchOrganization(page, beta.id);
  await expect(name).toHaveValue(beta.name);
  await expect(currency).toHaveValue("EUR");

  await page.getByRole("button", { name: "Save organization" }).click();
  await expect(page.getByText("Organization updated.")).toBeVisible();

  const savedBeta = await organizationDetails(page, beta.id);
  expect(savedBeta.name).toBe(beta.name);
  expect(savedBeta.default_currency).toBe("EUR");
  const savedAlpha = await organizationDetails(page, alpha.id);
  expect(savedAlpha.name).toBe(alpha.name);
});

test("document filters reset when the organization changes", async ({
  page,
}) => {
  const { alpha, beta } = await registerWithTwoOrganizations(
    page,
    "orgswitch-filter",
  );
  const alphaFilename = "filter-alpha.pdf";
  const betaFilename = "filter-beta.pdf";
  await uploadInvoice(page, alpha.id, CLEAN_PDF, alphaFilename);
  await uploadInvoice(page, beta.id, CLEAN_PDF, betaFilename);

  await open(page, "/documents");
  await switchOrganization(page, alpha.id);
  await expect(page.getByRole("link", { name: alphaFilename })).toBeVisible();
  await page.locator("#document_search").fill("filter-alpha");
  await page.locator("#document_status").selectOption("approved");
  await page.getByRole("button", { name: "Apply" }).click();
  await expect(page.locator("#document_search")).toHaveValue("filter-alpha");
  await expect(page.locator("#document_status")).toHaveValue("approved");

  await switchOrganization(page, beta.id);
  await expect(page.locator("#document_search")).toHaveValue("");
  await expect(page.locator("#document_status")).toHaveValue("");
  await expect(page.getByRole("link", { name: betaFilename })).toBeVisible();
});

test("document pagination resets when the organization changes", async ({
  page,
}) => {
  const { alpha, beta } = await registerWithTwoOrganizations(
    page,
    "orgswitch-paging",
  );
  for (let index = 1; index <= 21; index += 1) {
    await uploadInvoice(page, alpha.id, CLEAN_PDF, `alpha-page-${index}.pdf`, {
      allowDuplicate: true,
    });
  }
  const betaFilename = "beta-page-one.pdf";
  await uploadInvoice(page, beta.id, CLEAN_PDF, betaFilename);

  await open(page, "/documents");
  await switchOrganization(page, alpha.id);
  await expect(page.getByText("Showing 1–20 of 21")).toBeVisible();
  await page.getByRole("button", { name: "Next" }).click();
  await expect(page.getByText("Showing 21–21 of 21")).toBeVisible();

  await switchOrganization(page, beta.id);
  await expect(page.getByText("Showing 1–1 of 1")).toBeVisible();
  await expect(page.getByRole("link", { name: betaFilename })).toBeVisible();
});

test("filters reset on approvals, activity and execution history", async ({
  page,
}) => {
  const { alpha, beta } = await registerWithTwoOrganizations(
    page,
    "orgswitch-filters",
  );

  await open(page, "/approvals");
  await page.locator("#approval_status").selectOption("approved");
  await page.locator("#approval_search").fill("stale approval filter");
  await page.getByRole("button", { name: "Apply" }).click();
  await expect(page.locator("#approval_status")).toHaveValue("approved");
  await switchOrganization(page, alpha.id);
  await expect(page.locator("#approval_status")).toHaveValue(
    "pending_approval",
  );
  await expect(page.locator("#approval_search")).toHaveValue("");

  await open(page, "/activity");
  await page.locator("#activity_action").selectOption("document.approved");
  await switchOrganization(page, beta.id);
  await expect(page.locator("#activity_action")).toHaveValue("");

  await open(page, "/automation/executions");
  await page.getByLabel("Filter by execution status").selectOption("failed");
  await switchOrganization(page, alpha.id);
  await expect(page.getByLabel("Filter by execution status")).toHaveValue("");
});
