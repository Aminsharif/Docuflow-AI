import { expect, test } from "@playwright/test";
import path from "node:path";

import {
  approveDocument,
  createIntegration,
  getDocument,
  getInvoice,
  open,
  registerAndCreateOrg,
  retryExecution,
  submitForApproval,
  testIntegration,
  uploadInvoice,
  waitForDocumentStatus,
  waitForExecutionStatus,
} from "./support/api";

const CLEAN_PDF = path.join(process.cwd(), "e2e/fixtures/clean-invoice.pdf");
const FAIL_ONCE_PDF = path.join(
  process.cwd(),
  "e2e/fixtures/fail-once-invoice.pdf",
);

test.beforeEach(async ({ request }) => {
  await request.post("http://127.0.0.1:9100/reset");
});

test("processing failure is shown and retry returns the document to review", async ({
  page,
}) => {
  const { organization } = await registerAndCreateOrg(page, "processing");
  const document = await uploadInvoice(
    page,
    organization.id,
    FAIL_ONCE_PDF,
    "e2e-fail-once-invoice.pdf",
  );
  await waitForDocumentStatus(page, document.id, "failed");

  await open(page, `/documents/${document.id}`);
  await expect(
    page.getByRole("heading", { name: "e2e-fail-once-invoice.pdf" }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Retry processing" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Retry processing" }).click();

  await waitForDocumentStatus(page, document.id, "review_required");
  await open(page, `/documents/${document.id}`);
  await expect(page.getByLabel("Invoice number")).toHaveValue("E2E-FAIL-2002");
  const invoice = await getInvoice(page, document.id);
  expect(invoice.vendor_name).toBe("E2E Demo Supplies Ltd");
});

test("automation failure can be retried from execution history", async ({
  page,
}) => {
  const { organization } = await registerAndCreateOrg(page, "automation");
  const integration = await createIntegration(
    page,
    organization.id,
    "http://127.0.0.1:9100/webhook-fail-once",
  );
  await testIntegration(page, organization.id, integration.id);

  const document = await uploadInvoice(
    page,
    organization.id,
    CLEAN_PDF,
    "e2e-automation-invoice.pdf",
  );
  let current = await waitForDocumentStatus(
    page,
    document.id,
    "review_required",
  );
  await submitForApproval(page, document.id, current.version);
  current = await waitForDocumentStatus(page, document.id, "pending_approval");
  await approveDocument(page, document.id, current.version);
  await waitForDocumentStatus(page, document.id, "approved");

  const failed = await waitForExecutionStatus(
    page,
    organization.id,
    document.id,
    "failed",
  );

  await retryExecution(page, organization.id, failed.id);
  await waitForExecutionStatus(page, organization.id, document.id, "running");

  expect((await getDocument(page, document.id)).status).toBe("approved");
});
