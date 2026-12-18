import { expect, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";

export const API = "/api/v1";
export const PASSWORD = "correct-horse-battery-staple";

export interface Organization {
  id: string;
  name: string;
}

export interface DocumentRecord {
  id: string;
  filename: string;
  status: string;
  version: number;
}

export interface InvoiceRecord {
  id: string;
  version: number;
  vendor_name: string | null;
  invoice_number: string | null;
}

export interface ExecutionRecord {
  id: string;
  document_id: string;
  status: string;
}

export function uniqueEmail(prefix: string): string {
  const suffix = `${Date.now()}-${Math.random().toString(16).slice(2, 8)}`;
  return `${prefix}-${suffix}@example.com`;
}

export async function open(page: Page, path: string): Promise<void> {
  await page.goto(path);
  await page.waitForLoadState("networkidle");
}

async function csrfToken(page: Page): Promise<string> {
  await page.request.get(`${API}/auth/csrf`);
  const cookies = await page.context().cookies();
  const token = cookies.find(
    (cookie) => cookie.name === "docuflow_csrf",
  )?.value;
  if (!token) {
    throw new Error("CSRF cookie was not set by the API.");
  }
  return token;
}

async function unsafeRequest(
  page: Page,
  path: string,
  options: Record<string, unknown>,
) {
  const token = await csrfToken(page);
  const response = await page.request.fetch(`${API}${path}`, {
    ...options,
    headers: {
      ...(options.headers as Record<string, string> | undefined),
      "X-CSRF-Token": token,
    },
  });
  if (!response.ok()) {
    throw new Error(
      `${path} failed: ${response.status()} ${await response.text()}`,
    );
  }
  return response;
}

export async function registerViaApi(
  page: Page,
  email: string,
  displayName = "E2E User",
): Promise<void> {
  await unsafeRequest(page, "/auth/register", {
    method: "POST",
    data: { email, password: PASSWORD, display_name: displayName },
  });
}

export async function createOrgViaApi(
  page: Page,
  name: string,
  defaultCurrency?: string,
): Promise<Organization> {
  const response = await unsafeRequest(page, "/organizations", {
    method: "POST",
    data: {
      name,
      ...(defaultCurrency ? { default_currency: defaultCurrency } : {}),
    },
  });
  return (await response.json()) as Organization;
}

export async function currentOrg(page: Page): Promise<Organization> {
  const response = await page.request.get(`${API}/organizations/current`);
  expect(response.ok()).toBeTruthy();
  return (await response.json()) as Organization;
}

export async function registerAndCreateOrg(
  page: Page,
  prefix: string,
): Promise<{ email: string; organization: Organization }> {
  const email = uniqueEmail(prefix);
  await registerViaApi(page, email, `${prefix} User`);
  const organization = await createOrgViaApi(page, `${prefix} Org`);
  return { email, organization };
}

export async function uploadInvoice(
  page: Page,
  organizationId: string,
  filePath: string,
  filename: string,
  options?: { allowDuplicate?: boolean },
): Promise<DocumentRecord> {
  const query = options?.allowDuplicate ? "?allow_duplicate=true" : "";
  const response = await unsafeRequest(
    page,
    `/organizations/${organizationId}/documents${query}`,
    {
      method: "POST",
      multipart: {
        file: {
          name: filename,
          mimeType: "application/pdf",
          buffer: readFileSync(filePath),
        },
      },
    },
  );
  return (await response.json()) as DocumentRecord;
}

export async function getDocument(
  page: Page,
  documentId: string,
): Promise<DocumentRecord> {
  const response = await page.request.get(`${API}/documents/${documentId}`);
  expect(response.ok()).toBeTruthy();
  return (await response.json()) as DocumentRecord;
}

export async function getInvoice(
  page: Page,
  documentId: string,
): Promise<InvoiceRecord> {
  const response = await page.request.get(
    `${API}/documents/${documentId}/invoice`,
  );
  expect(response.ok()).toBeTruthy();
  return (await response.json()) as InvoiceRecord;
}

export async function processDocument(
  page: Page,
  documentId: string,
): Promise<void> {
  await unsafeRequest(page, `/documents/${documentId}/process`, {
    method: "POST",
  });
}

export async function retryDocument(
  page: Page,
  documentId: string,
): Promise<void> {
  await unsafeRequest(page, `/documents/${documentId}/retry`, {
    method: "POST",
  });
}

export async function submitForApproval(
  page: Page,
  documentId: string,
  version: number,
): Promise<void> {
  await unsafeRequest(page, `/documents/${documentId}/submit-for-approval`, {
    method: "POST",
    data: { version },
  });
}

export async function approveDocument(
  page: Page,
  documentId: string,
  version: number,
): Promise<void> {
  await unsafeRequest(page, `/documents/${documentId}/approve`, {
    method: "POST",
    data: { version },
  });
}

export async function rejectDocument(
  page: Page,
  documentId: string,
  version: number,
  comment?: string,
): Promise<void> {
  await unsafeRequest(page, `/documents/${documentId}/reject`, {
    method: "POST",
    data: { version, comment },
  });
}

export async function createIntegration(
  page: Page,
  organizationId: string,
  webhookUrl: string,
): Promise<{ id: string }> {
  const response = await unsafeRequest(
    page,
    `/organizations/${organizationId}/integrations`,
    {
      method: "POST",
      data: {
        type: "n8n",
        name: `E2E integration ${Date.now()}`,
        webhook_url: webhookUrl,
        signing_secret: "e2e-signing-secret-value",
      },
    },
  );
  return (await response.json()) as { id: string };
}

export async function testIntegration(
  page: Page,
  organizationId: string,
  integrationId: string,
): Promise<void> {
  const response = await unsafeRequest(
    page,
    `/organizations/${organizationId}/integrations/${integrationId}/test`,
    { method: "POST" },
  );
  const integration = (await response.json()) as {
    status: string;
    last_test_error: string | null;
  };
  expect(
    integration.status,
    integration.last_test_error ?? "Integration connection test failed.",
  ).toBe("active");
}

export async function listExecutions(
  page: Page,
  organizationId: string,
): Promise<ExecutionRecord[]> {
  const response = await page.request.get(
    `${API}/organizations/${organizationId}/automation/executions?limit=20`,
  );
  expect(response.ok()).toBeTruthy();
  const body = (await response.json()) as { items: ExecutionRecord[] };
  return body.items;
}

export async function retryExecution(
  page: Page,
  organizationId: string,
  executionId: string,
): Promise<void> {
  await unsafeRequest(
    page,
    `/organizations/${organizationId}/automation/executions/${executionId}/retry`,
    { method: "POST" },
  );
}

export async function waitForDocumentStatus(
  page: Page,
  documentId: string,
  status: string,
  timeout = 30_000,
): Promise<DocumentRecord> {
  let current: DocumentRecord | undefined;
  await expect
    .poll(
      async () => {
        current = await getDocument(page, documentId);
        return current.status;
      },
      { timeout, intervals: [500, 1000, 2000] },
    )
    .toBe(status);
  if (!current) {
    throw new Error("Document was not observed.");
  }
  return current;
}

export async function waitForExecutionStatus(
  page: Page,
  organizationId: string,
  documentId: string,
  status: string,
  timeout = 30_000,
): Promise<ExecutionRecord> {
  let current: ExecutionRecord | undefined;
  await expect
    .poll(
      async () => {
        const executions = await listExecutions(page, organizationId);
        current = executions.find(
          (execution) => execution.document_id === documentId,
        );
        return current?.status ?? "missing";
      },
      { timeout, intervals: [500, 1000, 2000] },
    )
    .toBe(status);
  if (!current) {
    throw new Error("Execution was not observed.");
  }
  return current;
}
