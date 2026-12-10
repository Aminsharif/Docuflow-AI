"use client";

import Link from "next/link";
import { FileText, RefreshCw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { DocumentStatusBadge } from "@/components/documents/document-status";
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
import { documentsApi, getErrorMessage } from "@/lib/api/client";
import type { Document } from "@/lib/api/types";

const STATUS_FILTERS = [
  "",
  "uploaded",
  "queued",
  "processing",
  "review_required",
  "pending_approval",
  "approved",
  "rejected",
  "failed",
];

function formatDate(value: string): string {
  return new Date(value).toLocaleString();
}

export default function DocumentsPage() {
  const { current, loading: organizationsLoading } = useOrganizations();
  const [documents, setDocuments] = useState<Document[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState("");

  const load = useCallback(async () => {
    if (!current) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const listing = await documentsApi.list(current.id, {
        limit: 50,
        status: status || undefined,
      });
      setDocuments(listing.items);
      setError(null);
    } catch (caught) {
      setError(getErrorMessage(caught));
    } finally {
      setLoading(false);
    }
  }, [current, status]);

  useEffect(() => {
    // Fetching the organization's documents is an external-system sync.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load]);

  if (organizationsLoading) {
    return <p className="text-sm text-muted-foreground">Loading workspace…</p>;
  }

  if (!current) {
    return (
      <p className="text-sm text-muted-foreground">
        Create or select an organization to view documents.
      </p>
    );
  }

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-sm font-medium text-muted-foreground">Documents</p>
          <h1 className="text-3xl font-semibold tracking-tight">
            {current.name}
          </h1>
          <p className="text-sm text-muted-foreground">
            Uploaded invoices, extraction state and review progress.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Select
            aria-label="Filter by status"
            value={status}
            onChange={(event) => setStatus(event.target.value)}
            className="w-48"
          >
            {STATUS_FILTERS.map((value) => (
              <option key={value || "all"} value={value}>
                {value ? value.replaceAll("_", " ") : "All statuses"}
              </option>
            ))}
          </Select>
          <Button variant="outline" onClick={() => void load()} disabled={loading}>
            <RefreshCw aria-hidden="true" /> Refresh
          </Button>
        </div>
      </div>

      {error ? (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      ) : null}

      <Card aria-busy={loading}>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <FileText aria-hidden="true" className="h-5 w-5" />
            Invoices
          </CardTitle>
          <CardDescription>
            {documents.length} document{documents.length === 1 ? "" : "s"} shown.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="space-y-2" aria-label="Loading documents">
              <div className="h-14 animate-pulse rounded bg-muted" />
              <div className="h-14 animate-pulse rounded bg-muted" />
              <div className="h-14 animate-pulse rounded bg-muted" />
            </div>
          ) : documents.length === 0 ? (
            <p className="rounded-lg border bg-muted/40 p-4 text-sm text-muted-foreground">
              No documents match this filter.
            </p>
          ) : (
            <ul className="divide-y rounded-lg border">
              {documents.map((document) => (
                <li key={document.id}>
                  <Link
                    href={`/documents/${document.id}`}
                    className="flex flex-wrap items-center gap-3 px-4 py-3 hover:bg-muted/60 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                  >
                    <FileText
                      aria-hidden="true"
                      className="h-4 w-4 text-muted-foreground"
                    />
                    <span className="min-w-0 flex-1 truncate text-sm font-medium">
                      {document.filename}
                    </span>
                    <DocumentStatusBadge status={document.status} />
                    <span className="text-xs text-muted-foreground">
                      {document.page_count} page
                      {document.page_count === 1 ? "" : "s"}
                    </span>
                    <span className="text-xs text-muted-foreground">
                      {formatDate(document.created_at)}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
