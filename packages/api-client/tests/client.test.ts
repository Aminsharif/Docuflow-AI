import { afterEach, describe, expect, it, vi } from "vitest";

import {
  ApiError,
  createApiClient,
  getErrorMessage,
  type DemoSession,
  type User,
} from "../src";

const USER: User = {
  id: "11111111-1111-1111-1111-111111111111",
  email: "owner@example.com",
  display_name: "Owner",
  status: "active",
  email_verified_at: null,
  created_at: "2026-12-09T00:00:00Z",
};

const CSRF_COOKIE = "docuflow_csrf";

const DEMO: DemoSession = {
  id: "33333333-3333-3333-3333-333333333333",
  organization_id: "44444444-4444-4444-4444-444444444444",
  user_id: "55555555-5555-5555-5555-555555555555",
  expires_at: "2026-12-11T12:00:00Z",
  remaining_seconds: 3600,
  quotas: {
    limits: { upload: 0, revalidate: 10, review: 20, approval: 5 },
    usage: { upload: 0, revalidate: 0, review: 0, approval: 0 },
  },
  sandbox_notice: "Sandbox demo.",
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

type FetchHandler = (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>;

function fetchMock(handler: FetchHandler): typeof fetch {
  return vi.fn(handler) as unknown as typeof fetch;
}

afterEach(() => {
  document.cookie = `${CSRF_COOKIE}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/`;
});

describe("createApiClient", () => {
  it("requests the current user", async () => {
    const fetchImpl = fetchMock(async (input) => {
      expect(String(input)).toBe("/api/v1/users/me");
      return jsonResponse(USER);
    });
    const api = createApiClient({ fetchImpl });

    await expect(api.auth.me()).resolves.toEqual(USER);
  });

  it("bootstraps CSRF and sends the header on unsafe requests", async () => {
    document.cookie = `${CSRF_COOKIE}=csrf-token-123; path=/`;
    const calls: Array<{ url: string; init?: RequestInit }> = [];
    const fetchImpl = fetchMock(async (input, init) => {
      const url = String(input);
      calls.push({ url, init });
      if (url.endsWith("/auth/csrf")) {
        return jsonResponse({ csrf_token: "csrf-token-123" });
      }
      return jsonResponse(USER);
    });
    const api = createApiClient({ fetchImpl });

    await api.auth.login({ email: "owner@example.com", password: "correct-horse-battery" });

    expect(calls).toHaveLength(2);
    expect(calls[0]?.url).toBe("/api/v1/auth/csrf");
    expect(calls[1]?.url).toBe("/api/v1/auth/login");
    const headers = new Headers(calls[1]?.init?.headers);
    expect(headers.get("X-CSRF-Token")).toBe("csrf-token-123");
    expect(headers.get("Content-Type")).toBe("application/json");
  });

  it("starts a demo session with CSRF", async () => {
    document.cookie = `${CSRF_COOKIE}=csrf-token-123; path=/`;
    const calls: Array<{ url: string; init?: RequestInit }> = [];
    const fetchImpl = fetchMock(async (input, init) => {
      const url = String(input);
      calls.push({ url, init });
      if (url.endsWith("/auth/csrf")) {
        return jsonResponse({ csrf_token: "csrf-token-123" });
      }
      return jsonResponse(DEMO, 201);
    });
    const api = createApiClient({ fetchImpl });

    await expect(api.demo.start()).resolves.toEqual(DEMO);

    expect(calls).toHaveLength(2);
    expect(calls[1]?.url).toBe("/api/v1/demo/sessions");
    expect(calls[1]?.init?.method).toBe("POST");
  });

  it("deletes a document with CSRF", async () => {
    document.cookie = `${CSRF_COOKIE}=csrf-token-123; path=/`;
    const calls: Array<{ url: string; init?: RequestInit }> = [];
    const fetchImpl = fetchMock(async (input, init) => {
      const url = String(input);
      calls.push({ url, init });
      if (url.endsWith("/auth/csrf")) {
        return jsonResponse({ csrf_token: "csrf-token-123" });
      }
      return new Response(null, { status: 202 });
    });
    const api = createApiClient({ fetchImpl });

    await expect(api.documents.delete("document-1")).resolves.toBeUndefined();

    expect(calls[1]?.url).toBe("/api/v1/documents/document-1");
    expect(calls[1]?.init?.method).toBe("DELETE");
  });

  it("uploads a document as multipart form data", async () => {
    document.cookie = `${CSRF_COOKIE}=csrf-token-123; path=/`;
    const calls: Array<{ url: string; init?: RequestInit }> = [];
    const documentBody = {
      id: "99999999-9999-9999-9999-999999999999",
      organization_id: "44444444-4444-4444-4444-444444444444",
      filename: "invoice.pdf",
      mime_type: "application/pdf",
      size_bytes: 1024,
      checksum: "a".repeat(64),
      page_count: 1,
      status: "queued",
      version: 1,
      created_at: "2026-12-11T00:00:00Z",
    };
    const fetchImpl = fetchMock(async (input, init) => {
      const url = String(input);
      calls.push({ url, init });
      if (url.endsWith("/auth/csrf")) {
        return jsonResponse({ csrf_token: "csrf-token-123" });
      }
      return jsonResponse(documentBody, 201);
    });
    const api = createApiClient({ fetchImpl });
    const file = new File(["invoice"], "invoice.pdf", {
      type: "application/pdf",
    });

    await expect(api.documents.upload("org-1", file)).resolves.toEqual(
      documentBody,
    );

    expect(calls[1]?.url).toBe("/api/v1/organizations/org-1/documents");
    expect(calls[1]?.init?.method).toBe("POST");
    expect(calls[1]?.init?.body).toBeInstanceOf(FormData);
    const form = calls[1]?.init?.body as FormData;
    expect((form.get("file") as File).name).toBe("invoice.pdf");
    const headers = calls[1]?.init?.headers as Record<string, string>;
    expect(headers["Content-Type"]).toBeUndefined();
  });

  it("maps an error envelope to ApiError", async () => {
    document.cookie = `${CSRF_COOKIE}=csrf-token-123; path=/`;
    const fetchImpl = fetchMock(async (input) => {
      if (String(input).endsWith("/auth/csrf")) {
        return jsonResponse({ csrf_token: "csrf-token-123" });
      }
      return jsonResponse(
        {
          error: {
            code: "invalid_credentials",
            message: "Invalid email or password.",
            details: null,
            request_id: "req-1",
          },
        },
        401,
      );
    });
    const api = createApiClient({ fetchImpl });

    await expect(
      api.auth.login({ email: "owner@example.com", password: "wrong-password" }),
    ).rejects.toMatchObject({
      name: "ApiError",
      status: 401,
      code: "invalid_credentials",
      message: "Invalid email or password.",
      requestId: "req-1",
    });
  });

  it("notifies on 401 responses and still rejects with ApiError", async () => {
    const onUnauthorized = vi.fn();
    const fetchImpl = fetchMock(async () =>
      jsonResponse(
        {
          error: {
            code: "unauthenticated",
            message: "Authentication is required.",
            details: null,
            request_id: "req-2",
          },
        },
        401,
      ),
    );
    const api = createApiClient({ fetchImpl, onUnauthorized });

    await expect(api.auth.me()).rejects.toMatchObject({
      status: 401,
      code: "unauthenticated",
    });
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });

  it("does not notify on non-401 errors", async () => {
    const onUnauthorized = vi.fn();
    const fetchImpl = fetchMock(async () =>
      jsonResponse(
        {
          error: {
            code: "forbidden",
            message: "You do not have permission to perform this action.",
          },
        },
        403,
      ),
    );
    const api = createApiClient({ fetchImpl, onUnauthorized });

    await expect(api.auth.me()).rejects.toMatchObject({ status: 403 });
    expect(onUnauthorized).not.toHaveBeenCalled();
  });

  it("handles 204 responses without a body", async () => {
    document.cookie = `${CSRF_COOKIE}=csrf-token-123; path=/`;
    const fetchImpl = fetchMock(async (input) => {
      if (String(input).endsWith("/auth/csrf")) {
        return jsonResponse({ csrf_token: "csrf-token-123" });
      }
      return new Response(null, { status: 204 });
    });
    const api = createApiClient({ fetchImpl });

    await expect(api.auth.logout()).resolves.toBeUndefined();
  });

  it("uses a generic validation message", () => {
    const error = new ApiError("Request validation failed.", { status: 422 });

    expect(getErrorMessage(error)).toBe("Please check the form and try again.");
  });

  it("reports network failures safely", async () => {
    const fetchImpl = fetchMock(async () => {
      throw new TypeError("fetch failed");
    });
    const api = createApiClient({ fetchImpl });

    await expect(api.auth.me()).rejects.toMatchObject({
      status: 0,
      code: "network_error",
    });
  });

  it("encodes document list filters", async () => {
    const fetchImpl = fetchMock(async (input) => {
      expect(String(input)).toBe(
        "/api/v1/organizations/org-1/documents?limit=10&status=review_required",
      );
      return jsonResponse({
        items: [],
        total: 0,
        limit: 10,
        offset: 0,
      });
    });
    const api = createApiClient({ fetchImpl });

    await expect(
      api.documents.list("org-1", { limit: 10, status: "review_required" }),
    ).resolves.toMatchObject({ total: 0 });
  });

  it("patches an invoice with CSRF protection", async () => {
    document.cookie = `${CSRF_COOKIE}=csrf-token-123; path=/`;
    const calls: Array<{ url: string; init?: RequestInit }> = [];
    const fetchImpl = fetchMock(async (input, init) => {
      const url = String(input);
      calls.push({ url, init });
      if (url.endsWith("/auth/csrf")) {
        return jsonResponse({ csrf_token: "csrf-token-123" });
      }
      return jsonResponse({ id: "invoice-1", version: 2 });
    });
    const api = createApiClient({ fetchImpl });

    await api.invoices.update("doc-1", { version: 1, total: "127.00" });

    expect(calls[1]?.url).toBe("/api/v1/documents/doc-1/invoice");
    expect(calls[1]?.init?.method).toBe("PATCH");
    expect(JSON.parse(String(calls[1]?.init?.body))).toEqual({
      version: 1,
      total: "127.00",
    });
  });

  it("sends review decisions with comments", async () => {
    document.cookie = `${CSRF_COOKIE}=csrf-token-123; path=/`;
    let decisionBody: unknown;
    const fetchImpl = fetchMock(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/auth/csrf")) {
        return jsonResponse({ csrf_token: "csrf-token-123" });
      }
      expect(url).toBe("/api/v1/documents/doc-1/reject");
      decisionBody = JSON.parse(String(init?.body));
      return jsonResponse({ id: "doc-1", status: "rejected", version: 5 });
    });
    const api = createApiClient({ fetchImpl });

    await api.reviews.reject("doc-1", 4, "Wrong supplier");

    expect(decisionBody).toEqual({ version: 4, comment: "Wrong supplier" });
  });

  it("requests extraction history with a limit", async () => {
    const fetchImpl = fetchMock(async (input) => {
      expect(String(input)).toBe(
        "/api/v1/documents/doc-1/extractions?limit=5",
      );
      return jsonResponse({ items: [] });
    });
    const api = createApiClient({ fetchImpl });

    await expect(api.extractions.list("doc-1", 5)).resolves.toEqual({
      items: [],
    });
  });

  it("encodes approvals queue filters", async () => {
    const fetchImpl = fetchMock(async (input) => {
      expect(String(input)).toBe(
        "/api/v1/organizations/org-1/approvals?status=pending_approval&q=alpha&limit=10&offset=0",
      );
      return jsonResponse({ items: [], total: 0, limit: 10, offset: 0 });
    });
    const api = createApiClient({ fetchImpl });

    await expect(
      api.approvals.list("org-1", {
        status: "pending_approval",
        q: "alpha",
        limit: 10,
        offset: 0,
      }),
    ).resolves.toMatchObject({ total: 0 });
  });

  it("encodes audit timeline filters", async () => {
    const fetchImpl = fetchMock(async (input) => {
      expect(String(input)).toBe(
        "/api/v1/organizations/org-1/audit-logs?action=document.approved&limit=20",
      );
      return jsonResponse({ items: [], total: 0, limit: 20, offset: 0 });
    });
    const api = createApiClient({ fetchImpl });

    await expect(
      api.activity.list("org-1", { action: "document.approved", limit: 20 }),
    ).resolves.toMatchObject({ total: 0 });
  });

  it("creates an integration with CSRF protection", async () => {
    document.cookie = `${CSRF_COOKIE}=csrf-token-123; path=/`;
    const calls: Array<{ url: string; init?: RequestInit }> = [];
    const fetchImpl = fetchMock(async (input, init) => {
      const url = String(input);
      calls.push({ url, init });
      if (url.endsWith("/auth/csrf")) {
        return jsonResponse({ csrf_token: "csrf-token-123" });
      }
      return jsonResponse({ id: "integration-1", status: "unverified" });
    });
    const api = createApiClient({ fetchImpl });

    await api.integrations.create("org-1", {
      type: "n8n",
      name: "Sandbox",
      webhook_url: "https://n8n.example.com/webhook/token",
      signing_secret: "a-signing-secret-value",
    });

    expect(calls[1]?.url).toBe("/api/v1/organizations/org-1/integrations");
    expect(calls[1]?.init?.method).toBe("POST");
    expect(JSON.parse(String(calls[1]?.init?.body))).toMatchObject({
      type: "n8n",
      name: "Sandbox",
    });
  });

  it("retries an execution with CSRF protection", async () => {
    document.cookie = `${CSRF_COOKIE}=csrf-token-123; path=/`;
    const calls: Array<{ url: string; init?: RequestInit }> = [];
    const fetchImpl = fetchMock(async (input, init) => {
      const url = String(input);
      calls.push({ url, init });
      if (url.endsWith("/auth/csrf")) {
        return jsonResponse({ csrf_token: "csrf-token-123" });
      }
      return jsonResponse({ id: "execution-1", status: "retry_scheduled" });
    });
    const api = createApiClient({ fetchImpl });

    await api.executions.retry("org-1", "execution-1");

    expect(calls[1]?.url).toBe(
      "/api/v1/organizations/org-1/automation/executions/execution-1/retry",
    );
    expect(calls[1]?.init?.method).toBe("POST");
  });
});
