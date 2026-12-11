"use client";

import Link from "next/link";
import { FileText, RefreshCw, Search } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { DocumentStatusBadge } from "@/components/documents/document-status";
import { UploadDocuments } from "@/components/documents/upload-documents";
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
const PAGE_SIZE = 20;

function formatDate(value: string): string {
  return new Date(value).toLocaleString();
}

function formatInvoiceDate(value: string | null | undefined): string {
  if (!value) {
    return "—";
  }
  return new Date(`${value}T00:00:00`).toLocaleDateString();
}

function formatTotal(
  currency: string | null | undefined,
  total: string | null | undefined,
): string {
  if (!total) {
    return "—";
  }
  return `${currency ?? ""} ${total}`.trim();
}

export default function DocumentsPage() {
  const { current, loading: organizationsLoading } = useOrganizations();
  const [documents, setDocuments] = useState<Document[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [appliedDateFrom, setAppliedDateFrom] = useState("");
  const [appliedDateTo, setAppliedDateTo] = useState("");

  const load = useCallback(
    async (
      nextOffset: number,
      filters?: {
        status?: string;
        q?: string;
        date_from?: string;
        date_to?: string;
      },
    ) => {
      if (!current) {
        setLoading(false);
        return;
      }
      const nextStatus = filters?.status ?? status;
      const nextSearch = filters?.q ?? appliedSearch;
      const nextDateFrom = filters?.date_from ?? appliedDateFrom;
      const nextDateTo = filters?.date_to ?? appliedDateTo;
      setLoading(true);
      try {
        const listing = await documentsApi.list(current.id, {
          limit: PAGE_SIZE,
          offset: nextOffset,
          status: nextStatus || undefined,
          q: nextSearch || undefined,
          date_from: nextDateFrom || undefined,
          date_to: nextDateTo || undefined,
        });
        setDocuments(listing.items);
        setTotal(listing.total);
        setError(null);
      } catch (caught) {
        setError(getErrorMessage(caught));
      } finally {
        setLoading(false);
      }
    },
    [appliedDateFrom, appliedDateTo, appliedSearch, current, status],
  );

  useEffect(() => {
    // Fetching the organization's documents is an external-system sync.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load(offset);
  }, [load, offset]);

  function applyFilters(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const nextSearch = search.trim();
    setOffset(0);
    setAppliedSearch(nextSearch);
    setAppliedDateFrom(dateFrom);
    setAppliedDateTo(dateTo);
    void load(0, {
      status,
      q: nextSearch,
      date_from: dateFrom,
      date_to: dateTo,
    });
  }

  function resetFilters() {
    setSearch("");
    setStatus("");
    setDateFrom("");
    setDateTo("");
    setAppliedSearch("");
    setAppliedDateFrom("");
    setAppliedDateTo("");
    setOffset(0);
    void load(0, { status: "", q: "", date_from: "", date_to: "" });
  }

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

  const canUpload = current.role !== "viewer" && !current.is_demo;
  const pageStart = total === 0 ? 0 : offset + 1;
  const pageEnd = Math.min(offset + documents.length, total);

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
        <Button variant="outline" onClick={() => void load(offset)} disabled={loading}>
          <RefreshCw aria-hidden="true" /> Refresh
        </Button>
      </div>

      <Card>
        <CardContent className="pt-6">
          {canUpload ? (
            <UploadDocuments
              organizationId={current.id}
              onUploaded={() => {
                setOffset(0);
                void load(0);
              }}
            />
          ) : (
            <p className="text-sm text-muted-foreground">
              {current.is_demo
                ? "Uploads are disabled in this demo workspace."
                : "Your role cannot upload documents."}
            </p>
          )}
        </CardContent>
      </Card>

      <form
        onSubmit={applyFilters}
        className="flex flex-wrap items-end gap-2 rounded-xl border bg-card p-4 shadow-sm"
      >
        <div className="min-w-48 flex-1 space-y-1.5">
          <label htmlFor="document_search" className="text-sm font-medium">
            Search
          </label>
          <Input
            id="document_search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Filename, vendor or invoice number"
          />
        </div>
        <div className="w-44 space-y-1.5">
          <label htmlFor="document_status" className="text-sm font-medium">
            Status
          </label>
          <Select
            id="document_status"
            value={status}
            onChange={(event) => setStatus(event.target.value)}
          >
            {STATUS_FILTERS.map((value) => (
              <option key={value || "all"} value={value}>
                {value ? value.replaceAll("_", " ") : "All statuses"}
              </option>
            ))}
          </Select>
        </div>
        <div className="w-40 space-y-1.5">
          <label htmlFor="document_date_from" className="text-sm font-medium">
            Uploaded from
          </label>
          <Input
            id="document_date_from"
            type="date"
            value={dateFrom}
            onChange={(event) => setDateFrom(event.target.value)}
          />
        </div>
        <div className="w-40 space-y-1.5">
          <label htmlFor="document_date_to" className="text-sm font-medium">
            Uploaded to
          </label>
          <Input
            id="document_date_to"
            type="date"
            value={dateTo}
            onChange={(event) => setDateTo(event.target.value)}
          />
        </div>
        <Button type="submit" variant="outline">
          <Search aria-hidden="true" /> Apply
        </Button>
        <Button type="button" variant="ghost" onClick={resetFilters}>
          Reset
        </Button>
      </form>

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
            {total === 0
              ? "No documents"
              : `Showing ${pageStart}–${pageEnd} of ${total}`}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {loading ? (
            <div className="space-y-2" aria-label="Loading documents">
              <div className="h-12 animate-pulse rounded bg-muted" />
              <div className="h-12 animate-pulse rounded bg-muted" />
              <div className="h-12 animate-pulse rounded bg-muted" />
            </div>
          ) : documents.length === 0 ? (
            <p className="rounded-lg border bg-muted/40 p-4 text-sm text-muted-foreground">
              No documents match these filters.
            </p>
          ) : (
            <div className="overflow-x-auto rounded-lg border">
              <table className="w-full text-left text-sm">
                <thead className="bg-muted/50 text-xs tracking-wide text-muted-foreground uppercase">
                  <tr>
                    <th scope="col" className="px-4 py-3 font-medium">
                      File
                    </th>
                    <th scope="col" className="px-4 py-3 font-medium">
                      Vendor
                    </th>
                    <th scope="col" className="px-4 py-3 font-medium">
                      Invoice
                    </th>
                    <th scope="col" className="px-4 py-3 font-medium">
                      Invoice date
                    </th>
                    <th scope="col" className="px-4 py-3 font-medium">
                      Total
                    </th>
                    <th scope="col" className="px-4 py-3 font-medium">
                      Status
                    </th>
                    <th scope="col" className="px-4 py-3 font-medium">
                      Uploaded
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {documents.map((document) => (
                    <tr key={document.id} className="hover:bg-muted/40">
                      <td className="px-4 py-3">
                        <Link
                          href={`/documents/${document.id}`}
                          className="flex items-center gap-2 font-medium text-primary underline-offset-4 hover:underline"
                        >
                          <FileText
                            aria-hidden="true"
                            className="h-4 w-4 shrink-0"
                          />
                          <span className="max-w-56 truncate">
                            {document.filename}
                          </span>
                        </Link>
                        <span className="text-xs text-muted-foreground">
                          {document.page_count} page
                          {document.page_count === 1 ? "" : "s"}
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        {document.vendor_name ?? "—"}
                      </td>
                      <td className="px-4 py-3">
                        {document.invoice_number ?? "—"}
                      </td>
                      <td className="px-4 py-3">
                        {formatInvoiceDate(document.invoice_date)}
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap">
                        {formatTotal(document.currency, document.total)}
                      </td>
                      <td className="px-4 py-3">
                        <DocumentStatusBadge status={document.status} />
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap text-xs text-muted-foreground">
                        {formatDate(document.created_at)}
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
