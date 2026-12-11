"use client";

import Link from "next/link";
import {
  Activity,
  ArrowRight,
  Building2,
  CheckCircle2,
  CircleDashed,
  FileText,
  ShieldCheck,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { CreateOrganizationForm } from "@/components/organizations/create-organization-form";
import { useOrganizations } from "@/components/providers/organization-provider";
import { useSession } from "@/components/providers/session-provider";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Select } from "@/components/ui/select";
import { dashboardApi, getErrorMessage } from "@/lib/api/client";
import type { Dashboard } from "@/lib/api/types";

const ROLE_LABELS: Record<string, string> = {
  owner: "Owner",
  admin: "Admin",
  reviewer: "Reviewer",
  approver: "Approver",
  viewer: "Viewer",
};

const ACTION_LABELS: Record<string, string> = {
  "document.submitted_for_approval": "Submitted for approval",
  "document.approved": "Approved",
  "document.rejected": "Rejected",
  "document.deleted": "Deleted",
  "workflow.retry_requested": "Workflow retry requested",
};

const FOUNDATION_ITEMS = [
  "Cookie sessions with CSRF protection",
  "Organizations, memberships and server-side roles",
  "PostgreSQL schema with versioned migrations",
];

function formatDateTime(value: string): string {
  return new Date(value).toLocaleString();
}

export default function DashboardPage() {
  const { user } = useSession();
  const {
    organizations,
    current,
    loading,
    error,
    refresh,
    createOrganization,
  } = useOrganizations();
  const [days, setDays] = useState(30);
  const [summary, setSummary] = useState<Dashboard | null>(null);
  const [summaryLoading, setSummaryLoading] = useState(false);
  const [summaryError, setSummaryError] = useState<string | null>(null);

  const loadSummary = useCallback(async () => {
    if (!current) {
      setSummary(null);
      return;
    }
    setSummaryLoading(true);
    try {
      const result = await dashboardApi.get(current.id, days);
      setSummary(result);
      setSummaryError(null);
    } catch (caught) {
      setSummaryError(getErrorMessage(caught));
    } finally {
      setSummaryLoading(false);
    }
  }, [current, days]);

  useEffect(() => {
    // Loading the summary is an external-system sync.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void loadSummary();
  }, [loadSummary]);

  return (
    <div className="mx-auto max-w-6xl space-y-8">
      <div className="flex flex-col gap-2">
        <p className="text-sm font-medium text-muted-foreground">Dashboard</p>
        <h1 className="text-3xl font-semibold tracking-tight">
          Welcome{user ? `, ${user.display_name}` : ""}
        </h1>
        <p className="max-w-2xl text-sm text-muted-foreground">
          Uploaded invoices are extracted, validated and ready for review. Open a
          document to correct fields, then submit it for approval.
        </p>
        <div className="flex flex-wrap gap-4">
          <Link
            href="/documents"
            className="inline-flex w-fit items-center gap-1 text-sm font-medium text-primary underline-offset-4 hover:underline"
          >
            Open documents <ArrowRight aria-hidden="true" className="h-4 w-4" />
          </Link>
          <Link
            href="/approvals"
            className="inline-flex w-fit items-center gap-1 text-sm font-medium text-primary underline-offset-4 hover:underline"
          >
            Approval queue <ArrowRight aria-hidden="true" className="h-4 w-4" />
          </Link>
        </div>
      </div>

      {error ? (
        <Alert variant="destructive">
          <AlertDescription className="flex flex-wrap items-center gap-3">
            {error}
            <Button variant="outline" size="sm" onClick={() => void refresh()}>
              Retry
            </Button>
          </AlertDescription>
        </Alert>
      ) : null}

      {loading ? (
        <Card aria-busy="true">
          <CardHeader>
            <div className="h-5 w-40 animate-pulse rounded bg-muted" />
            <div className="h-4 w-64 animate-pulse rounded bg-muted" />
          </CardHeader>
          <CardContent>
            <div className="h-20 animate-pulse rounded-lg bg-muted" />
          </CardContent>
        </Card>
      ) : null}

      {!loading && !current ? (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Building2 aria-hidden="true" className="h-5 w-5" />
              Create your first organization
            </CardTitle>
            <CardDescription>
              Organizations isolate documents, members and automation. You
              become the Owner of the organization you create.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <CreateOrganizationForm onCreate={createOrganization} />
          </CardContent>
        </Card>
      ) : null}

      {current ? (
        <>
          {summaryError ? (
            <Alert variant="destructive">
              <AlertDescription className="flex flex-wrap items-center gap-3">
                {summaryError}
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => void loadSummary()}
                >
                  Retry
                </Button>
              </AlertDescription>
            </Alert>
          ) : null}

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="flex items-center gap-2 text-lg font-semibold">
                <Building2 aria-hidden="true" className="h-5 w-5" />
                {current.name}
              </h2>
              <p className="text-sm text-muted-foreground">
                {summary
                  ? `Document activity in the last ${summary.window_days} days`
                  : "Document activity summary"}
              </p>
            </div>
            <div className="flex items-center gap-2">
              <Badge variant="outline">
                {ROLE_LABELS[current.role] ?? current.role}
              </Badge>
              <Select
                aria-label="Summary window"
                value={String(days)}
                onChange={(event) => setDays(Number(event.target.value))}
                className="w-36"
              >
                <option value="7">Last 7 days</option>
                <option value="30">Last 30 days</option>
                <option value="90">Last 90 days</option>
              </Select>
            </div>
          </div>

          {summaryLoading || !summary ? (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
              {Array.from({ length: 5 }).map((_, index) => (
                <div
                  key={index}
                  className="h-24 animate-pulse rounded-xl bg-muted"
                />
              ))}
            </div>
          ) : (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
              {[
                {
                  label: "Documents",
                  value: summary.counts.total_documents,
                  icon: FileText,
                },
                {
                  label: "Awaiting review",
                  value: summary.counts.review_required,
                  icon: CircleDashed,
                },
                {
                  label: "Pending approval",
                  value: summary.counts.pending_approval,
                  icon: Activity,
                },
                {
                  label: "Approved",
                  value: summary.counts.approved,
                  icon: CheckCircle2,
                },
                {
                  label: "Failed",
                  value: summary.counts.failed,
                  icon: CircleDashed,
                },
              ].map(({ label, value, icon: Icon }) => (
                <Card key={label}>
                  <CardContent className="space-y-1 pt-6">
                    <p className="flex items-center gap-2 text-xs font-medium tracking-wide text-muted-foreground uppercase">
                      <Icon aria-hidden="true" className="h-3.5 w-3.5" />
                      {label}
                    </p>
                    <p className="text-3xl font-semibold tracking-tight">
                      {value}
                    </p>
                  </CardContent>
                </Card>
              ))}
            </div>
          )}

          <div className="grid gap-6 lg:grid-cols-[1.4fr_1fr]">
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Activity aria-hidden="true" className="h-5 w-5" />
                  Recent activity
                </CardTitle>
                <CardDescription>
                  Audit events from the selected window.
                </CardDescription>
              </CardHeader>
              <CardContent>
                {summary && summary.recent_activity.length > 0 ? (
                  <ul className="divide-y rounded-lg border">
                    {summary.recent_activity.map((entry) => (
                      <li
                        key={entry.id}
                        className="flex flex-wrap items-center gap-2 px-3 py-2 text-sm"
                      >
                        <span className="min-w-0 flex-1">
                          {ACTION_LABELS[entry.action] ?? entry.action}
                          {entry.actor_name ? ` · ${entry.actor_name}` : ""}
                        </span>
                        <span className="text-xs text-muted-foreground">
                          {formatDateTime(entry.created_at)}
                        </span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="rounded-lg border bg-muted/40 p-4 text-sm text-muted-foreground">
                    No audit events in this window.
                  </p>
                )}
                <Link
                  href="/activity"
                  className="mt-3 inline-flex items-center gap-1 text-sm font-medium text-primary underline-offset-4 hover:underline"
                >
                  Open activity <ArrowRight aria-hidden="true" className="h-4 w-4" />
                </Link>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <ShieldCheck aria-hidden="true" className="h-5 w-5" />
                  Security baseline
                </CardTitle>
                <CardDescription>
                  Implemented and covered by backend tests.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                {FOUNDATION_ITEMS.map((item) => (
                  <div key={item} className="flex gap-3 text-sm">
                    <CheckCircle2
                      aria-hidden="true"
                      className="mt-0.5 h-4 w-4 text-emerald-600"
                    />
                    <span>{item}</span>
                  </div>
                ))}
                {organizations.length > 1 ? (
                  <p className="text-xs text-muted-foreground">
                    Use the organization selector in the header to switch.
                    Access is re-checked by the API on every request.
                  </p>
                ) : null}
              </CardContent>
            </Card>
          </div>
        </>
      ) : null}
    </div>
  );
}
