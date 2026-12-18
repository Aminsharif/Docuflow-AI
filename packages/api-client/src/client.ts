import type { components } from "./generated/schema";

type Schemas = components["schemas"];

export type User = Schemas["UserResponse"];
export type LoginInput = Schemas["LoginRequest"];
export type RegisterInput = Schemas["RegisterRequest"];
export type Member = Schemas["MemberResponse"];
export type MemberList = Schemas["MemberListResponse"];
export type Invitation = Schemas["InvitationResponse"];
export type InvitationList = Schemas["InvitationListResponse"];
export type InvitationCreateInput = Schemas["InvitationCreate"];
export type Document = Schemas["DocumentResponse"];
export type DocumentList = Schemas["DocumentListResponse"];
export type DownloadUrl = Schemas["DownloadUrlResponse"];
export type Invoice = Schemas["InvoiceResponse"];
export type InvoiceUpdateInput = Schemas["InvoiceUpdate"];
export type InvoiceItemUpdateInput = Schemas["InvoiceItemUpdate"];
export type ValidationReport = Schemas["ValidationResponse"];
export type ValidationFinding = Schemas["ValidationFindingResponse"];
export type ExtractionRun = Schemas["ExtractionRunResponse"];
export type ExtractionRunList = Schemas["ExtractionRunListResponse"];
export type ApprovalQueueItem = Schemas["ApprovalQueueItem"];
export type ApprovalQueue = Schemas["ApprovalQueueResponse"];
export type AuditLogItem = Schemas["AuditLogItem"];
export type AuditLogList = Schemas["AuditLogListResponse"];
export type Integration = Schemas["IntegrationResponse"];
export type IntegrationList = Schemas["IntegrationListResponse"];
export type IntegrationCreateInput = Schemas["IntegrationCreate"];
export type IntegrationUpdateInput = Schemas["IntegrationUpdate"];
export type WorkflowExecution = Schemas["WorkflowExecutionResponse"];
export type WorkflowExecutionList = Schemas["WorkflowExecutionListResponse"];
export type DemoSession = Schemas["DemoSessionResponse"];
export type Dashboard = Schemas["DashboardResponse"];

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
  /** Called once for any response that indicates the session is unauthorized. */
  onUnauthorized?: () => void;
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  headers?: Record<string, string>;
  query?: Record<string, string | number | boolean | null | undefined>;
}

export interface DocumentListQuery {
  limit?: number;
  offset?: number;
  status?: string;
  q?: string;
  date_from?: string;
  date_to?: string;
}

export interface ApprovalListQuery {
  status?: "all" | "pending_approval" | "approved" | "rejected";
  q?: string;
  limit?: number;
  offset?: number;
}

export interface AuditLogQuery {
  action?: string;
  resource_type?: string;
  resource_id?: string;
  actor_id?: string;
  limit?: number;
  offset?: number;
}

export interface ExecutionListQuery {
  status?:
    | "pending"
    | "dispatched"
    | "running"
    | "succeeded"
    | "failed"
    | "timed_out"
    | "retry_scheduled";
  integration_id?: string;
  limit?: number;
  offset?: number;
}

export interface ApiClient {
  auth: {
    me: () => Promise<User>;
    login: (input: LoginInput) => Promise<User>;
    register: (input: RegisterInput) => Promise<User>;
    logout: () => Promise<void>;
    logoutAll: () => Promise<void>;
    updateMe: (displayName: string) => Promise<User>;
    forgotPassword: (email: string) => Promise<{ message: string }>;
    resetPassword: (token: string, newPassword: string) => Promise<void>;
    verifyEmail: (token: string) => Promise<User>;
    resendVerification: () => Promise<{ message: string }>;
  };
  organizations: {
    list: () => Promise<OrganizationList>;
    current: () => Promise<Organization>;
    create: (input: CreateOrganizationInput) => Promise<Organization>;
    switch: (organizationId: string) => Promise<Organization>;
    update: (
      organizationId: string,
      input: { name?: string; default_currency?: string },
    ) => Promise<Organization>;
    members: (
      organizationId: string,
      query?: { limit?: number; offset?: number },
    ) => Promise<MemberList>;
    updateMemberRole: (
      organizationId: string,
      userId: string,
      role: string,
    ) => Promise<Member>;
    removeMember: (organizationId: string, userId: string) => Promise<void>;
  };
  invitations: {
    list: (organizationId: string) => Promise<InvitationList>;
    create: (
      organizationId: string,
      input: InvitationCreateInput,
    ) => Promise<Invitation>;
    revoke: (organizationId: string, invitationId: string) => Promise<void>;
    accept: (
      token: string,
    ) => Promise<{ organization_id: string; organization_name: string; role: string }>;
  };
  demo: {
    start: () => Promise<DemoSession>;
    current: () => Promise<DemoSession>;
  };
  dashboard: {
    get: (organizationId: string, days?: number) => Promise<Dashboard>;
  };
  documents: {
    list: (
      organizationId: string,
      query?: DocumentListQuery,
    ) => Promise<DocumentList>;
    upload: (
      organizationId: string,
      file: File,
      options?: { idempotencyKey?: string; allowDuplicate?: boolean },
    ) => Promise<Document>;
    get: (documentId: string) => Promise<Document>;
    delete: (documentId: string) => Promise<void>;
    process: (documentId: string) => Promise<Document>;
    retry: (documentId: string) => Promise<Document>;
    downloadUrl: (documentId: string) => Promise<DownloadUrl>;
  };
  invoices: {
    get: (documentId: string) => Promise<Invoice>;
    update: (
      documentId: string,
      input: InvoiceUpdateInput,
    ) => Promise<Invoice>;
  };
  validations: {
    get: (documentId: string) => Promise<ValidationReport>;
    revalidate: (documentId: string) => Promise<ValidationReport>;
  };
  reviews: {
    submit: (documentId: string, version: number) => Promise<Document>;
    approve: (
      documentId: string,
      version: number,
      comment?: string,
    ) => Promise<Document>;
    reject: (
      documentId: string,
      version: number,
      comment?: string,
    ) => Promise<Document>;
  };
  extractions: {
    list: (documentId: string, limit?: number) => Promise<ExtractionRunList>;
  };
  approvals: {
    list: (
      organizationId: string,
      query?: ApprovalListQuery,
    ) => Promise<ApprovalQueue>;
  };
  activity: {
    list: (
      organizationId: string,
      query?: AuditLogQuery,
    ) => Promise<AuditLogList>;
  };
  integrations: {
    list: (organizationId: string) => Promise<IntegrationList>;
    get: (organizationId: string, integrationId: string) => Promise<Integration>;
    create: (
      organizationId: string,
      input: IntegrationCreateInput,
    ) => Promise<Integration>;
    update: (
      organizationId: string,
      integrationId: string,
      input: IntegrationUpdateInput,
    ) => Promise<Integration>;
    test: (
      organizationId: string,
      integrationId: string,
    ) => Promise<Integration>;
  };
  executions: {
    list: (
      organizationId: string,
      query?: ExecutionListQuery,
    ) => Promise<WorkflowExecutionList>;
    get: (
      organizationId: string,
      executionId: string,
    ) => Promise<WorkflowExecution>;
    retry: (
      organizationId: string,
      executionId: string,
    ) => Promise<WorkflowExecution>;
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
      if (response.status === 401) {
        config.onUnauthorized?.();
      }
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
    const headers: Record<string, string> = {
      Accept: "application/json",
      ...options.headers,
    };

    const isFormData =
      typeof FormData !== "undefined" && options.body instanceof FormData;
    if (options.body !== undefined && !isFormData && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }
    if (UNSAFE_METHODS.has(method)) {
      headers["X-CSRF-Token"] = await ensureCsrfToken();
    }

    const query = new URLSearchParams();
    for (const [key, value] of Object.entries(options.query ?? {})) {
      if (value !== undefined && value !== null && value !== "") {
        query.set(key, String(value));
      }
    }
    const queryString = query.toString();
    const url = `${baseUrl}${path}${queryString ? `?${queryString}` : ""}`;

    let response: Response;
    try {
      response = await fetchImpl(url, {
        method,
        credentials: "same-origin",
        headers,
        body:
          options.body === undefined
            ? undefined
            : isFormData
              ? (options.body as FormData)
              : JSON.stringify(options.body),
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
      if (response.status === 401) {
        config.onUnauthorized?.();
      }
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
      updateMe: (displayName) =>
        request<User>("/users/me", {
          method: "PATCH",
          body: { display_name: displayName },
        }),
      forgotPassword: (email) =>
        request<{ message: string }>("/auth/forgot-password", {
          method: "POST",
          body: { email },
        }),
      resetPassword: (token, newPassword) =>
        request<void>("/auth/reset-password", {
          method: "POST",
          body: { token, new_password: newPassword },
        }),
      verifyEmail: (token) =>
        request<User>("/auth/verify-email", {
          method: "POST",
          body: { token },
        }),
      resendVerification: () =>
        request<{ message: string }>("/auth/verify-email/resend", {
          method: "POST",
        }),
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
      update: (organizationId, input) =>
        request<Organization>(
          `/organizations/${encodeURIComponent(organizationId)}`,
          { method: "PATCH", body: input },
        ),
      members: (organizationId, query) =>
        request<MemberList>(
          `/organizations/${encodeURIComponent(organizationId)}/members`,
          {
            query: {
              limit: query?.limit,
              offset: query?.offset,
            },
          },
        ),
      updateMemberRole: (organizationId, userId, role) =>
        request<Member>(
          `/organizations/${encodeURIComponent(organizationId)}/members/${encodeURIComponent(userId)}`,
          { method: "PATCH", body: { role } },
        ),
      removeMember: (organizationId, userId) =>
        request<void>(
          `/organizations/${encodeURIComponent(organizationId)}/members/${encodeURIComponent(userId)}`,
          { method: "DELETE" },
        ),
    },
    invitations: {
      list: (organizationId) =>
        request<InvitationList>(
          `/organizations/${encodeURIComponent(organizationId)}/invitations`,
        ),
      create: (organizationId, input) =>
        request<Invitation>(
          `/organizations/${encodeURIComponent(organizationId)}/invitations`,
          { method: "POST", body: input },
        ),
      revoke: (organizationId, invitationId) =>
        request<void>(
          `/organizations/${encodeURIComponent(organizationId)}/invitations/${encodeURIComponent(invitationId)}`,
          { method: "DELETE" },
        ),
      accept: (token) =>
        request<{
          organization_id: string;
          organization_name: string;
          role: string;
        }>("/invitations/accept", { method: "POST", body: { token } }),
    },
    demo: {
      start: () => request<DemoSession>("/demo/sessions", { method: "POST" }),
      current: () => request<DemoSession>("/demo/session"),
    },
    dashboard: {
      get: (organizationId, days = 30) =>
        request<Dashboard>(
          `/organizations/${encodeURIComponent(organizationId)}/dashboard`,
          { query: { days } },
        ),
    },
    documents: {
      list: (organizationId, query) =>
        request<DocumentList>(
          `/organizations/${encodeURIComponent(organizationId)}/documents`,
          {
            query: {
              limit: query?.limit,
              offset: query?.offset,
              status: query?.status,
              q: query?.q,
              date_from: query?.date_from,
              date_to: query?.date_to,
            },
          },
        ),
      upload: (organizationId, file, options) => {
        const form = new FormData();
        form.append("file", file);
        return request<Document>(
          `/organizations/${encodeURIComponent(organizationId)}/documents`,
          {
            method: "POST",
            body: form,
            query: { allow_duplicate: options?.allowDuplicate },
            headers: options?.idempotencyKey
              ? { "Idempotency-Key": options.idempotencyKey }
              : undefined,
          },
        );
      },
      get: (documentId) =>
        request<Document>(`/documents/${encodeURIComponent(documentId)}`),
      delete: async (documentId) => {
        await request<unknown>(`/documents/${encodeURIComponent(documentId)}`, {
          method: "DELETE",
        });
      },
      process: (documentId) =>
        request<Document>(
          `/documents/${encodeURIComponent(documentId)}/process`,
          { method: "POST" },
        ),
      retry: (documentId) =>
        request<Document>(
          `/documents/${encodeURIComponent(documentId)}/retry`,
          { method: "POST" },
        ),
      downloadUrl: (documentId) =>
        request<DownloadUrl>(
          `/documents/${encodeURIComponent(documentId)}/download-url`,
          { method: "POST" },
        ),
    },
    invoices: {
      get: (documentId) =>
        request<Invoice>(`/documents/${encodeURIComponent(documentId)}/invoice`),
      update: (documentId, input) =>
        request<Invoice>(
          `/documents/${encodeURIComponent(documentId)}/invoice`,
          { method: "PATCH", body: input },
        ),
    },
    validations: {
      get: (documentId) =>
        request<ValidationReport>(
          `/documents/${encodeURIComponent(documentId)}/validation`,
        ),
      revalidate: (documentId) =>
        request<ValidationReport>(
          `/documents/${encodeURIComponent(documentId)}/revalidate`,
          { method: "POST" },
        ),
    },
    reviews: {
      submit: (documentId, version) =>
        request<Document>(
          `/documents/${encodeURIComponent(documentId)}/submit-for-approval`,
          { method: "POST", body: { version } },
        ),
      approve: (documentId, version, comment) =>
        request<Document>(
          `/documents/${encodeURIComponent(documentId)}/approve`,
          { method: "POST", body: { version, comment } },
        ),
      reject: (documentId, version, comment) =>
        request<Document>(
          `/documents/${encodeURIComponent(documentId)}/reject`,
          { method: "POST", body: { version, comment } },
        ),
    },
    extractions: {
      list: (documentId, limit) =>
        request<ExtractionRunList>(
          `/documents/${encodeURIComponent(documentId)}/extractions`,
          { query: { limit } },
        ),
    },
    approvals: {
      list: (organizationId, query) =>
        request<ApprovalQueue>(
          `/organizations/${encodeURIComponent(organizationId)}/approvals`,
          {
            query: {
              status: query?.status,
              q: query?.q,
              limit: query?.limit,
              offset: query?.offset,
            },
          },
        ),
    },
    activity: {
      list: (organizationId, query) =>
        request<AuditLogList>(
          `/organizations/${encodeURIComponent(organizationId)}/audit-logs`,
          {
            query: {
              action: query?.action,
              resource_type: query?.resource_type,
              resource_id: query?.resource_id,
              actor_id: query?.actor_id,
              limit: query?.limit,
              offset: query?.offset,
            },
          },
        ),
    },
    integrations: {
      list: (organizationId) =>
        request<IntegrationList>(
          `/organizations/${encodeURIComponent(organizationId)}/integrations`,
        ),
      get: (organizationId, integrationId) =>
        request<Integration>(
          `/organizations/${encodeURIComponent(organizationId)}/integrations/${encodeURIComponent(integrationId)}`,
        ),
      create: (organizationId, input) =>
        request<Integration>(
          `/organizations/${encodeURIComponent(organizationId)}/integrations`,
          { method: "POST", body: input },
        ),
      update: (organizationId, integrationId, input) =>
        request<Integration>(
          `/organizations/${encodeURIComponent(organizationId)}/integrations/${encodeURIComponent(integrationId)}`,
          { method: "PATCH", body: input },
        ),
      test: (organizationId, integrationId) =>
        request<Integration>(
          `/organizations/${encodeURIComponent(organizationId)}/integrations/${encodeURIComponent(integrationId)}/test`,
          { method: "POST" },
        ),
    },
    executions: {
      list: (organizationId, query) =>
        request<WorkflowExecutionList>(
          `/organizations/${encodeURIComponent(organizationId)}/automation/executions`,
          {
            query: {
              status: query?.status,
              integration_id: query?.integration_id,
              limit: query?.limit,
              offset: query?.offset,
            },
          },
        ),
      get: (organizationId, executionId) =>
        request<WorkflowExecution>(
          `/organizations/${encodeURIComponent(organizationId)}/automation/executions/${encodeURIComponent(executionId)}`,
        ),
      retry: (organizationId, executionId) =>
        request<WorkflowExecution>(
          `/organizations/${encodeURIComponent(organizationId)}/automation/executions/${encodeURIComponent(executionId)}/retry`,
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
