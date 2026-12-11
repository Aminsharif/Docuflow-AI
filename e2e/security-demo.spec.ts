import { expect, test } from "@playwright/test";
import path from "node:path";

import { open, registerAndCreateOrg, uploadInvoice } from "./support/api";

const CLEAN_PDF = path.join(process.cwd(), "e2e/fixtures/clean-invoice.pdf");

test.beforeEach(async ({ request }) => {
  await request.post("http://127.0.0.1:9100/reset");
});

test("one tenant cannot read another tenant's organization or document", async ({
  browser,
}) => {
  const contextA = await browser.newContext();
  const pageA = await contextA.newPage();
  const contextB = await browser.newContext();
  const pageB = await contextB.newPage();

  try {
    const tenantA = await registerAndCreateOrg(pageA, "tenant-a");
    const document = await uploadInvoice(
      pageA,
      tenantA.organization.id,
      CLEAN_PDF,
      "e2e-tenant-a.pdf",
    );

    await registerAndCreateOrg(pageB, "tenant-b");

    const orgResponse = await pageB.request.get(
      `/api/v1/organizations/${tenantA.organization.id}`,
    );
    expect(orgResponse.status()).toBe(404);

    const documentResponse = await pageB.request.get(
      `/api/v1/documents/${document.id}`,
    );
    expect(documentResponse.status()).toBe(404);

    await open(pageB, `/documents/${document.id}`);
    await expect(pageB.getByText("Document not found.")).toBeVisible();
  } finally {
    await contextA.close();
    await contextB.close();
  }
});

test("public demo starts isolated fixtures and shows the sandbox banner", async ({
  page,
}) => {
  await open(page, "/demo");
  await page.getByRole("button", { name: "Start sandbox demo" }).click();

  await expect(page).toHaveURL(/\/documents/);
  await expect(page.getByText("Sandbox demo.")).toBeVisible();
  await expect(page.getByText("demo-clean-invoice.pdf")).toBeVisible();
  await expect(page.getByText("demo-missing-field-invoice.pdf")).toBeVisible();
  await expect(page.getByText("demo-arithmetic-invoice.pdf")).toBeVisible();
});

test("public demo session expires and returns the visitor to login", async ({
  page,
}) => {
  test.slow();
  test.setTimeout(150_000);

  await open(page, "/demo");
  await page.getByRole("button", { name: "Start sandbox demo" }).click();
  await expect(page).toHaveURL(/\/documents/);

  await page.waitForTimeout(65_000);
  await open(page, "/documents");
  await expect(page).toHaveURL(/\/login/);
});
