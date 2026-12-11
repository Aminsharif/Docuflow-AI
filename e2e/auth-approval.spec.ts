import { expect, test } from "@playwright/test";
import path from "node:path";

import {
  currentOrg,
  getDocument,
  getInvoice,
  open,
  PASSWORD,
  registerAndCreateOrg,
  submitForApproval,
  uniqueEmail,
  uploadInvoice,
  waitForDocumentStatus,
} from "./support/api";

const CLEAN_PDF = path.join(process.cwd(), "e2e/fixtures/clean-invoice.pdf");

test.beforeEach(async ({ request }) => {
  await request.post("http://127.0.0.1:9100/reset");
});

test("register, log in, create an organization, edit, submit and approve", async ({
  page,
}) => {
  const email = uniqueEmail("approve");
  const organizationName = `E2E Approval ${Date.now()}`;

  await open(page, "/register");
  await page.getByLabel("Full name").fill("E2E Approval Owner");
  await page.getByLabel("Work email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/dashboard/);

  await page.getByRole("button", { name: "Log out" }).click();
  await expect(page).toHaveURL(/\/login/);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/dashboard/);

  await page.getByLabel("Organization name").fill(organizationName);
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(
    page.getByRole("heading", { name: organizationName }),
  ).toBeVisible();

  const organization = await currentOrg(page);
  const document = await uploadInvoice(
    page,
    organization.id,
    CLEAN_PDF,
    "e2e-clean-invoice.pdf",
  );
  await waitForDocumentStatus(page, document.id, "review_required");

  await open(page, `/documents/${document.id}`);
  await expect(
    page.getByRole("heading", { name: "e2e-clean-invoice.pdf" }),
  ).toBeVisible();

  await expect(page.getByLabel("Vendor", { exact: true })).toHaveValue(
    "E2E Demo Supplies Ltd",
  );
  await page
    .getByLabel("Vendor", { exact: true })
    .fill("E2E Corrected Supplies Ltd");
  await page
    .getByLabel("Reason for change (optional)")
    .fill("Corrected during E2E review");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect
    .poll(async () => (await getInvoice(page, document.id)).vendor_name, {
      timeout: 15_000,
    })
    .toBe("E2E Corrected Supplies Ltd");

  const reviewed = await getDocument(page, document.id);
  await submitForApproval(page, document.id, reviewed.version);
  await waitForDocumentStatus(page, document.id, "pending_approval");

  await open(page, "/approvals");
  const approvalCard = page
    .locator("li")
    .filter({ hasText: "e2e-clean-invoice.pdf" });
  await expect(approvalCard).toBeVisible();
  await approvalCard
    .getByLabel("Decision comment (optional)")
    .fill("E2E approved");
  await approvalCard.getByRole("button", { name: "Approve" }).click();

  await waitForDocumentStatus(page, document.id, "approved");
  const approved = await getDocument(page, document.id);
  expect(approved.status).toBe("approved");

  await open(page, "/activity");
  await expect(page.getByText("document.approved").first()).toBeVisible();
});

test("reject a reviewed document from the detail screen", async ({ page }) => {
  const { organization } = await registerAndCreateOrg(page, "reject");
  const document = await uploadInvoice(
    page,
    organization.id,
    CLEAN_PDF,
    "e2e-reject-invoice.pdf",
  );
  await waitForDocumentStatus(page, document.id, "review_required");

  await open(page, `/documents/${document.id}`);
  await expect(
    page.getByRole("heading", { name: "e2e-reject-invoice.pdf" }),
  ).toBeVisible();
  await page
    .getByLabel("Decision comment (optional)")
    .fill("Rejected by E2E test");
  await page.getByRole("button", { name: "Reject" }).click();

  await waitForDocumentStatus(page, document.id, "rejected");
  await expect(page.getByText("Rejected").first()).toBeVisible();
  expect((await getDocument(page, document.id)).status).toBe("rejected");
});
