"use client";

import { RefreshCw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { ActivityTimeline } from "@/components/activity/activity-timeline";
import { useOrganizations } from "@/components/providers/organization-provider";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Select } from "@/components/ui/select";
import { activityApi, getErrorMessage } from "@/lib/api/client";
import type { AuditLogItem, OrganizationRole } from "@/lib/api/types";

const AUDIT_ROLES = new Set<OrganizationRole>([
  "owner",
  "admin",
  "reviewer",
  "approver",
]);
const PAGE_SIZE = 20;

const ACTIONS = [
  { value: "", label: "All actions" },
  { value: "document.submitted_for_approval", label: "Submitted for approval" },
  { value: "document.approved", label: "Approved" },
  { value: "document.rejected", label: "Rejected" },
  { value: "workflow.retry_requested", label: "Workflow retry requested" },
];

export default function ActivityPage() {
  const { current, loading: organizationsLoading } = useOrganizations();
  const [action, setAction] = useState("");
  const [items, setItems] = useState<AuditLogItem[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const canRead = current ? AUDIT_ROLES.has(current.role) : false;

  const fetchActivity = useCallback(
    async (nextOffset: number, nextAction: string = action) => {
      if (!current || !canRead) {
        setLoading(false);
        return;
      }
      setLoading(true);
      try {
        const listing = await activityApi.list(current.id, {
          action: nextAction || undefined,
          limit: PAGE_SIZE,
          offset: nextOffset,
        });
        setItems(listing.items);
        setTotal(listing.total);
        setError(null);
      } catch (caught) {
        setError(getErrorMessage(caught));
      } finally {
        setLoading(false);
      }
    },
    [action, canRead, current],
  );

  useEffect(() => {
    // Loading the audit timeline is an external-system sync.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void fetchActivity(offset);
  }, [fetchActivity, offset]);

  if (organizationsLoading || !current) {
    return <p className="text-sm text-muted-foreground">Loading workspace…</p>;
  }

  if (!canRead) {
    return (
      <Alert>
        <AlertDescription>
          Activity history is available to Reviewers, Approvers, Admins and
          Owners.
        </AlertDescription>
      </Alert>
    );
  }

  const pageStart = total === 0 ? 0 : offset + 1;
  const pageEnd = Math.min(offset + items.length, total);

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div>
        <p className="text-sm font-medium text-muted-foreground">Activity</p>
        <h1 className="text-3xl font-semibold tracking-tight">Audit timeline</h1>
        <p className="text-sm text-muted-foreground">
          {current.name} · newest events first.
        </p>
      </div>

      <div className="flex flex-wrap items-end gap-2 rounded-xl border bg-card p-4 shadow-sm">
        <div className="w-56 space-y-1.5">
          <label htmlFor="activity_action" className="text-sm font-medium">
            Action
          </label>
          <Select
            id="activity_action"
            value={action}
            onChange={(event) => {
              const next = event.target.value;
              setAction(next);
              setOffset(0);
              void fetchActivity(0, next);
            }}
          >
            {ACTIONS.map((option) => (
              <option key={option.value || "all"} value={option.value}>
                {option.label}
              </option>
            ))}
          </Select>
        </div>
        <Button
          variant="outline"
          onClick={() => {
            setAction("");
            setOffset(0);
            void fetchActivity(0, "");
          }}
        >
          <RefreshCw aria-hidden="true" /> Reset
        </Button>
      </div>

      <Card aria-busy={loading}>
        <CardHeader>
          <CardTitle>Events</CardTitle>
          <CardDescription>
            {total === 0
              ? "No events"
              : `Showing ${pageStart}–${pageEnd} of ${total}`}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {error ? (
            <Alert variant="destructive">
              <AlertDescription className="flex flex-wrap items-center gap-3">
                {error}
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => void fetchActivity(offset)}
                >
                  Retry
                </Button>
              </AlertDescription>
            </Alert>
          ) : null}

          {loading ? (
            <div className="space-y-3" aria-label="Loading activity">
              <div className="h-14 animate-pulse rounded bg-muted" />
              <div className="h-14 animate-pulse rounded bg-muted" />
              <div className="h-14 animate-pulse rounded bg-muted" />
            </div>
          ) : (
            <ActivityTimeline items={items} />
          )}

          <div className="flex items-center justify-between gap-2 border-t pt-4">
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                const next = Math.max(0, offset - PAGE_SIZE);
                setOffset(next);
                void fetchActivity(next);
              }}
              disabled={offset === 0 || loading}
            >
              Previous
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                const next = offset + PAGE_SIZE;
                setOffset(next);
                void fetchActivity(next);
              }}
              disabled={offset + PAGE_SIZE >= total || loading}
            >
              Next
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
