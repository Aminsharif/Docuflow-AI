"use client";

import { RefreshCw, Search } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { ApprovalQueue } from "@/components/approvals/approval-queue";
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
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { approvalsApi, getErrorMessage, reviewsApi } from "@/lib/api/client";
import type {
  ApprovalQueueItem,
  OrganizationRole,
} from "@/lib/api/types";

const DECIDE_ROLES = new Set<OrganizationRole>([
  "owner",
  "admin",
  "approver",
]);
const PAGE_SIZE = 10;
type QueueStatus = "pending_approval" | "approved" | "rejected" | "all";

export default function ApprovalsPage() {
  const { current, loading: organizationsLoading } = useOrganizations();
  const [status, setStatus] = useState<QueueStatus>("pending_approval");
  const [search, setSearch] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");
  const [items, setItems] = useState<ApprovalQueueItem[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busyDocumentId, setBusyDocumentId] = useState<string | null>(null);

  const canDecide = current ? DECIDE_ROLES.has(current.role) : false;

  const fetchQueue = useCallback(
    async (
      nextOffset: number,
      nextStatus: QueueStatus = status,
      nextSearch: string = appliedSearch,
    ) => {
      if (!current || !canDecide) {
        setLoading(false);
        return;
      }
      setLoading(true);
      try {
        const listing = await approvalsApi.list(current.id, {
          status: nextStatus,
          q: nextSearch || undefined,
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
    [appliedSearch, canDecide, current, status],
  );

  useEffect(() => {
    // Loading the approvals queue is an external-system sync.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void fetchQueue(offset);
  }, [fetchQueue, offset]);

  async function decide(
    item: ApprovalQueueItem,
    decision: "approve" | "reject",
    comment: string,
  ) {
    setBusyDocumentId(item.document_id);
    setActionError(null);
    try {
      if (decision === "approve") {
        await reviewsApi.approve(
          item.document_id,
          item.document_version,
          comment || undefined,
        );
      } else {
        await reviewsApi.reject(
          item.document_id,
          item.document_version,
          comment || undefined,
        );
      }
      setOffset(0);
      await fetchQueue(0);
    } catch (caught) {
      setActionError(getErrorMessage(caught));
    } finally {
      setBusyDocumentId(null);
    }
  }

  function applyFilters(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setOffset(0);
    setAppliedSearch(search.trim());
    void fetchQueue(0, status, search.trim());
  }

  if (organizationsLoading || !current) {
    return <p className="text-sm text-muted-foreground">Loading workspace…</p>;
  }

  if (!canDecide) {
    return (
      <Alert>
        <AlertDescription>
          The approvals queue is available to Approvers, Admins and Owners.
        </AlertDescription>
      </Alert>
    );
  }

  const pageStart = total === 0 ? 0 : offset + 1;
  const pageEnd = Math.min(offset + items.length, total);

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div>
        <p className="text-sm font-medium text-muted-foreground">Approvals</p>
        <h1 className="text-3xl font-semibold tracking-tight">
          Decision queue
        </h1>
        <p className="text-sm text-muted-foreground">
          {current.name} · oldest pending documents first.
        </p>
      </div>

      <form
        onSubmit={applyFilters}
        className="flex flex-wrap items-end gap-2 rounded-xl border bg-card p-4 shadow-sm"
      >
        <div className="min-w-44 flex-1 space-y-1.5">
          <label htmlFor="approval_search" className="text-sm font-medium">
            Search
          </label>
          <Input
            id="approval_search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Vendor, invoice number or filename"
          />
        </div>
        <div className="w-44 space-y-1.5">
          <label htmlFor="approval_status" className="text-sm font-medium">
            Status
          </label>
          <Select
            id="approval_status"
            value={status}
            onChange={(event) => {
              const next = event.target.value as QueueStatus;
              setStatus(next);
              setOffset(0);
              void fetchQueue(0, next, appliedSearch);
            }}
          >
            <option value="pending_approval">Pending approval</option>
            <option value="approved">Approved</option>
            <option value="rejected">Rejected</option>
            <option value="all">All decisions</option>
          </Select>
        </div>
        <Button type="submit" variant="outline">
          <Search aria-hidden="true" /> Apply
        </Button>
        <Button
          type="button"
          variant="outline"
          onClick={() => {
            setSearch("");
            setAppliedSearch("");
            setOffset(0);
            void fetchQueue(0, status, "");
          }}
        >
          <RefreshCw aria-hidden="true" /> Reset
        </Button>
      </form>

      <Card aria-busy={loading}>
        <CardHeader>
          <CardTitle>Documents</CardTitle>
          <CardDescription>
            {total === 0
              ? "No documents"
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
                  onClick={() => void fetchQueue(offset)}
                >
                  Retry
                </Button>
              </AlertDescription>
            </Alert>
          ) : null}

          {loading ? (
            <div className="space-y-2" aria-label="Loading approvals">
              <div className="h-32 animate-pulse rounded bg-muted" />
              <div className="h-32 animate-pulse rounded bg-muted" />
            </div>
          ) : (
            <ApprovalQueue
              items={items}
              busyDocumentId={busyDocumentId}
              error={actionError}
              onApprove={(item, comment) =>
                void decide(item, "approve", comment)
              }
              onReject={(item, comment) => void decide(item, "reject", comment)}
            />
          )}

          <div className="flex items-center justify-between gap-2 border-t pt-4">
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                const next = Math.max(0, offset - PAGE_SIZE);
                setOffset(next);
                void fetchQueue(next);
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
                void fetchQueue(next);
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
