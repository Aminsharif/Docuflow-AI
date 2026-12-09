import type { components } from "./generated/schema";

type Schemas = components["schemas"];

export type User = Schemas["UserResponse"];
export type LoginInput = Schemas["LoginRequest"];
export type RegisterInput = Schemas["RegisterRequest"];
export type Member = Schemas["MemberResponse"];

export type OrganizationRole = "owner" | "admin" | "reviewer" | "approver" | "viewer";

type GeneratedOrganization = Schemas["OrganizationResponse"];
export type Organization = Omit<GeneratedOrganization, "role"> & {
  role: OrganizationRole;
};

type GeneratedOrganizationList = Schemas["OrganizationListResponse"];
export type OrganizationList = Omit<GeneratedOrganizationList, "items"> & {
  items: Organization[];
};

export interface CreateOrganizationInput {
  name: string;
  slug?: string | null;
  default_currency?: string;
}

interface ApiErrorEnvelope {
  error?: {
    code?: string;
    message?: string;
    details?: unknown;
    request_id?: string | null;
  };
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: unknown;
  readonly requestId: string | null;

  constructor(
    message: string,
    options: {
      status: number;
      code?: string;
      details?: unknown;
      requestId?: string | null;
    },
  ) {
    super(message);
    this.name = "ApiError";
    this.status = options.status;
    this.code = options.code ?? "request_failed";
    this.details = options.details ?? null;
    this.requestId = options.requestId ?? null;
  }
}

export interface ApiClientConfig {
  /** Base path without a trailing slash. Default: /api/v1 */
  baseUrl?: string;
  /** Cookie that carries the CSRF double-submit value. Default: docuflow_csrf */
  csrfCookieName?: string;
  /** Injectable fetch for tests or non-browser runtimes. */
  fetchImpl?: typeof fetch;
}

interface RequestOptions {
  method?: string;
  body?: unknown;
}

export interface ApiClient {
  auth: {
    me: () => Promise<User>;
    login: (input: LoginInput) => Promise<User>;
    register: (input: RegisterInput) => Promise<User>;
    logout: () => Promise<void>;
    logoutAll: () => Promise<void>;
  };
  organizations: {
    list: () => Promise<OrganizationList>;
    current: () => Promise<Organization>;
    create: (input: CreateOrganizationInput) => Promise<Organization>;
    switch: (organizationId: string) => Promise<Organization>;
  };
}

function readCookie(name: string): string | null {
  if (typeof document === "undefined") {
    return null;
  }
  const prefix = `${name}=`;
  const match = document.cookie.split("; ").find((row) => row.startsWith(prefix));
  return match ? decodeURIComponent(match.slice(prefix.length)) : null;
}

const UNSAFE_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);

export function createApiClient(config: ApiClientConfig = {}): ApiClient {
  const baseUrl = (config.baseUrl ?? "/api/v1").replace(/\/$/, "");
  const csrfCookieName = config.csrfCookieName ?? "docuflow_csrf";
  const fetchImpl = config.fetchImpl ?? fetch;

  async function ensureCsrfToken(): Promise<string> {
    let response: Response;
    try {
      response = await fetchImpl(`${baseUrl}/auth/csrf`, {
        credentials: "same-origin",
        cache: "no-store",
      });
    } catch {
      throw new ApiError(
        "Unable to reach the server. Check your connection and try again.",
        { status: 0, code: "network_error" },
      );
    }

    if (!response.ok) {
      throw new ApiError("Could not initialize CSRF protection.", {
        status: response.status,
        code: "csrf_init_failed",
      });
    }

    const token = readCookie(csrfCookieName);
    if (!token) {
      throw new ApiError("Could not initialize CSRF protection.", {
        status: 0,
        code: "csrf_cookie_missing",
      });
    }
    return token;
  }

  async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
    const method = (options.method ?? "GET").toUpperCase();
    const headers: Record<string, string> = { Accept: "application/json" };

    if (options.body !== undefined) {
      headers["Content-Type"] = "application/json";
    }
    if (UNSAFE_METHODS.has(method)) {
      headers["X-CSRF-Token"] = await ensureCsrfToken();
    }

    let response: Response;
    try {
      response = await fetchImpl(`${baseUrl}${path}`, {
        method,
        credentials: "same-origin",
        headers,
        body: options.body === undefined ? undefined : JSON.stringify(options.body),
        cache: "no-store",
      });
    } catch {
      throw new ApiError(
        "Unable to reach the server. Check your connection and try again.",
        { status: 0, code: "network_error" },
      );
    }

    if (response.status === 204) {
      return undefined as T;
    }

    const payload = (await response.json().catch(() => null)) as unknown;

    if (!response.ok) {
      const envelope = payload as ApiErrorEnvelope | null;
      throw new ApiError(envelope?.error?.message ?? "The request could not be completed.", {
        status: response.status,
        code: envelope?.error?.code ?? "request_failed",
        details: envelope?.error?.details,
        requestId: envelope?.error?.request_id ?? null,
      });
    }

    return payload as T;
  }

  return {
    auth: {
      me: () => request<User>("/users/me"),
      login: (input) => request<User>("/auth/login", { method: "POST", body: input }),
      register: (input) => request<User>("/auth/register", { method: "POST", body: input }),
      logout: () => request<void>("/auth/logout", { method: "POST" }),
      logoutAll: () => request<void>("/auth/logout-all", { method: "POST" }),
    },
    organizations: {
      list: () => request<OrganizationList>("/organizations"),
      current: () => request<Organization>("/organizations/current"),
      create: (input) =>
        request<Organization>("/organizations", { method: "POST", body: input }),
      switch: (organizationId) =>
        request<Organization>(
          `/organizations/${encodeURIComponent(organizationId)}/switch`,
          { method: "POST" },
        ),
    },
  };
}

export function getErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 422) {
      return "Please check the form and try again.";
    }
    return error.message;
  }
  return "Something went wrong. Please try again.";
}
