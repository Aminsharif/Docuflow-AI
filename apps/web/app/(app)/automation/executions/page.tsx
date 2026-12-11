"use client";

import Link from "next/link";
import { RefreshCw, RotateCcw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { useOrganizations } from "@/components/providers/organization-provider";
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
import { executionsApi, getErrorMessage } from "@/lib/api/client";
import type { WorkflowExecution } from "@/lib/api/types";

const PAGE_SIZE = 20;
const MANAGEMENT_ROLES = new Set(["owner", "admin"]);
const STATUSES = [
  "",
  "pending",
  "dispatched",
  "running",
  "succeeded",
  "failed",
  "timed_out",
  "retry_scheduled",
] as const;
const RETRYABLE = new Set(["failed", "timed_out"]);

function formatDateTime(value: string | null): string {
  return value ? new Date(value).toLocaleString() : "—";
}

export default function ExecutionsPage() {
  const { current, loading: organizationsLoading } = useOrganizations();
  const [status, setStatus] = useState("");
  const [items, setItems] = useState<WorkflowExecution[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const canRead = current ? MANAGEMENT_ROLES.has(current.role) : false;

  const load = useCallback(
    async (nextOffset: number, nextStatus: string = status) => {
      if (!current || !canRead) {
        setLoading(false);
        return;
      }
      setLoading(true);
      try {
        const listing = await executionsApi.list(current.id, {
          status: nextStatus ? (nextStatus as never) : undefined,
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
    [canRead, current, status],
  );

  useEffect(() => {
    // Loading execution history is an external-system sync.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load(offset);
  }, [load, offset]);

  async function retry(execution: WorkflowExecution) {
    if (!current) {
      return;
    }
    setBusyId(execution.id);
    setError(null);
    try {
      await executionsApi.retry(current.id, execution.id);
      await load(offset);
    } catch (caught) {
      setError(getErrorMessage(caught));
    } finally {
      setBusyId(null);
    }
  }

  if (organizationsLoading) {
    return <p className="text-sm text-muted-foreground">Loading workspace…</p>;
  }

  if (!current) {
    return (
      <p className="text-sm text-muted-foreground">
        Create or select an organization to view automation.
      </p>
    );
  }

  if (!canRead) {
    return (
      <Alert>
        <AlertDescription>
          Automation history is available to Owners and Admins.
        </AlertDescription>
      </Alert>
    );
  }

  const pageStart = total === 0 ? 0 : offset + 1;
  const pageEnd = Math.min(offset + items.length, total);

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-sm font-medium text-muted-foreground">
            Automation
          </p>
          <h1 className="text-3xl font-semibold tracking-tight">
            Execution history
          </h1>
          <p className="text-sm text-muted-foreground">
            Signed n8n deliveries for {current.name}.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Select
            aria-label="Filter by execution status"
            value={status}
            onChange={(event) => {
              const next = event.target.value;
              setStatus(next);
              setOffset(0);
              void load(0, next);
            }}
            className="w-44"
          >
            {STATUSES.map((value) => (
              <option key={value || "all"} value={value}>
                {value ? value.replaceAll("_", " ") : "All statuses"}
              </option>
            ))}
          </Select>
          <Button variant="outline" onClick={() => void load(offset)} disabled={loading}>
            <RefreshCw aria-hidden="true" /> Refresh
          </Button>
        </div>
      </div>

      <div className="flex flex-wrap gap-3 text-sm">
        <Link
          href="/automation"
          className="font-medium text-primary underline-offset-4 hover:underline"
        >
          Integration settings
        </Link>
      </div>

      {error ? (
        <Alert variant="destructive">
          <AlertDescription className="flex flex-wrap items-center gap-3">
            {error}
            <Button size="sm" variant="outline" onClick={() => void load(offset)}>
              Retry
            </Button>
          </AlertDescription>
        </Alert>
      ) : null}

      <Card aria-busy={loading}>
        <CardHeader>
          <CardTitle>Executions</CardTitle>
          <CardDescription>
            {total === 0
              ? "No executions"
              : `Showing ${pageStart}–${pageEnd} of ${total}`}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {loading ? (
            <div className="space-y-2" aria-label="Loading executions">
              <div className="h-12 animate-pulse rounded bg-muted" />
              <div className="h-12 animate-pulse rounded bg-muted" />
            </div>
          ) : items.length === 0 ? (
            <p className="rounded-lg border bg-muted/40 p-4 text-sm text-muted-foreground">
              No executions match this filter.
            </p>
          ) : (
            <div className="overflow-x-auto rounded-lg border">
              <table className="w-full text-left text-sm">
                <thead className="bg-muted/50 text-xs tracking-wide text-muted-foreground uppercase">
                  <tr>
                    <th scope="col" className="px-4 py-3 font-medium">
                      Status
                    </th>
                    <th scope="col" className="px-4 py-3 font-medium">
                      Event
                    </th>
                    <th scope="col" className="px-4 py-3 font-medium">
                      Document
                    </th>
                    <th scope="col" className="px-4 py-3 font-medium">
                      Integration
                    </th>
                    <th scope="col" className="px-4 py-3 font-medium">
                      Attempt
                    </th>
                    <th scope="col" className="px-4 py-3 font-medium">
                      Started
                    </th>
                    <th scope="col" className="px-4 py-3 font-medium">
                      Action
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {items.map((execution) => (
                    <tr key={execution.id} className="hover:bg-muted/40">
                      <td className="px-4 py-3">
                        <Badge variant="outline">
                          {execution.status.replaceAll("_", " ")}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 font-mono text-xs">
                        {execution.event_type}
                      </td>
                      <td className="px-4 py-3">
                        <Link
                          href={`/documents/${execution.document_id}`}
                          className="font-medium text-primary underline-offset-4 hover:underline"
                        >
                          Open
                        </Link>
                      </td>
                      <td className="px-4 py-3">
                        {execution.integration_name ?? "—"}
                      </td>
                      <td className="px-4 py-3">{execution.attempt}</td>
                      <td className="px-4 py-3 whitespace-nowrap text-xs text-muted-foreground">
                        {formatDateTime(execution.started_at)}
                      </td>
                      <td className="px-4 py-3">
                        {RETRYABLE.has(execution.status) ? (
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => void retry(execution)}
                            disabled={busyId === execution.id}
                          >
                            <RotateCcw aria-hidden="true" />
                            {busyId === execution.id ? "Retrying…" : "Retry"}
                          </Button>
                        ) : (
                          <span className="text-xs text-muted-foreground">—</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <div className="flex items-center justify-between gap-2 border-t pt-4">
            <Button
              variant="outline"
              size="sm"
              onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
              disabled={offset === 0 || loading}
            >
              Previous
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={() => setOffset(offset + PAGE_SIZE)}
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
