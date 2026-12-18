import { createApiClient } from "@docuflow/api-client";

export { ApiError, getErrorMessage } from "@docuflow/api-client";

type UnauthorizedHandler = () => void;

let unauthorizedHandler: UnauthorizedHandler | null = null;

export function setUnauthorizedHandler(
  handler: UnauthorizedHandler | null,
): void {
  unauthorizedHandler = handler;
}

const client = createApiClient({
  baseUrl: process.env.NEXT_PUBLIC_API_BASE_URL ?? "/api/v1",
  csrfCookieName: process.env.NEXT_PUBLIC_CSRF_COOKIE_NAME ?? "docuflow_csrf",
  onUnauthorized: () => unauthorizedHandler?.(),
});

export const authApi = client.auth;
export const organizationsApi = client.organizations;
export const invitationsApi = client.invitations;
export const demoApi = client.demo;
export const dashboardApi = client.dashboard;
export const documentsApi = client.documents;
export const invoicesApi = client.invoices;
export const validationsApi = client.validations;
export const reviewsApi = client.reviews;
export const extractionsApi = client.extractions;
export const approvalsApi = client.approvals;
export const activityApi = client.activity;
export const integrationsApi = client.integrations;
export const executionsApi = client.executions;
