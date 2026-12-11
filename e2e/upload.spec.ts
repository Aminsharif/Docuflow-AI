import { expect, test } from "@playwright/test";
import path from "node:path";

import {
  open,
  registerAndCreateOrg,
  waitForDocumentStatus,
} from "./support/api";

const CLEAN_PDF = path.join(process.cwd(), "e2e/fixtures/clean-invoice.pdf");

test.beforeEach(async ({ request }) => {
  await request.post("http://127.0.0.1:9100/reset");
});

test("uploads an invoice from the documents screen", async ({ page }) => {
  const { organization } = await registerAndCreateOrg(page, "upload");

  await open(page, "/documents");
  await expect(
    page.getByRole("heading", { name: organization.name }),
  ).toBeVisible();

  await page.getByLabel("Invoice files").setInputFiles(CLEAN_PDF);
  await expect(page.getByText("clean-invoice.pdf")).toBeVisible();
  await page.getByRole("button", { name: "Upload 1" }).click();

  await expect(
    page
      .getByRole("region", { name: "Upload invoices" })
      .getByText("Uploaded", { exact: true }),
  ).toBeVisible();
  const link = page.getByRole("link", { name: /clean-invoice\.pdf/ });
  await expect(link).toBeVisible();

  const href = await link.getAttribute("href");
  expect(href).toMatch(/\/documents\/[0-9a-f-]+$/);
  const documentId = href?.split("/").pop();
  expect(documentId).toBeTruthy();
  await waitForDocumentStatus(page, documentId as string, "review_required");

  await page.getByRole("button", { name: "Refresh" }).click();
  await expect(
    page.getByText("Review required", { exact: true }),
  ).toBeVisible();
});
