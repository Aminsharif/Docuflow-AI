import { afterEach, describe, expect, it, vi } from "vitest";

import {
  ApiError,
  createApiClient,
  getErrorMessage,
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
});
