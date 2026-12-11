"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import {
  ArrowLeft,
  ExternalLink,
  FileText,
  RefreshCw,
  Trash2,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { DocumentActions } from "@/components/documents/document-actions";
import { DocumentStatusBadge } from "@/components/documents/document-status";
import { InvoiceEditor } from "@/components/documents/invoice-editor";
import { ProcessingHistory } from "@/components/documents/processing-history";
import { ValidationPanel } from "@/components/documents/validation-panel";
import { useOrganizations } from "@/components/providers/organization-provider";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Spinner } from "@/components/ui/spinner";
import {
  documentsApi,
  extractionsApi,
  getErrorMessage,
  invoicesApi,
  reviewsApi,
  validationsApi,
} from "@/lib/api/client";
import type {
  Document,
  DownloadUrl,
  ExtractionRun,
  Invoice,
  InvoiceUpdateInput,
  OrganizationRole,
  ValidationReport,
} from "@/lib/api/types";
import { cn } from "@/lib/utils";

const REVIEW_ROLES = new Set<OrganizationRole>(["owner", "admin", "reviewer"]);

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDate(value: string): string {
  return new Date(value).toLocaleString();
}

export default function DocumentDetailPage() {
  const params = useParams<{ documentId: string }>();
  const router = useRouter();
  const documentId = params.documentId;
  const { current } = useOrganizations();

  const [document, setDocument] = useState<Document | null>(null);
  const [invoice, setInvoice] = useState<Invoice | null>(null);
  const [validation, setValidation] = useState<ValidationReport | null>(null);
  const [runs, setRuns] = useState<ExtractionRun[]>([]);
  const [download, setDownload] = useState<DownloadUrl | null>(null);
  const [loading, setLoading] = useState(true);
  const [relatedLoading, setRelatedLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [relatedError, setRelatedError] = useState<string | null>(null);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [actionBusy, setActionBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [revalidating, setRevalidating] = useState(false);

  const loadRelated = useCallback(async () => {
    setRelatedLoading(true);
    const [invoiceResult, validationResult, runsResult, downloadResult] =
      await Promise.allSettled([
        invoicesApi.get(documentId),
        validationsApi.get(documentId),
        extractionsApi.list(documentId, 20),
        documentsApi.downloadUrl(documentId),
      ]);

    setInvoice(
      invoiceResult.status === "fulfilled" ? invoiceResult.value : null,
    );
    setValidation(
      validationResult.status === "fulfilled" ? validationResult.value : null,
    );
    setRuns(runsResult.status === "fulfilled" ? runsResult.value.items : []);
    setDownload(
      downloadResult.status === "fulfilled" ? downloadResult.value : null,
    );

    const unexpected = [invoiceResult, validationResult].find(
      (result) =>
        result.status === "rejected" &&
        !(result.reason instanceof Error && "status" in result.reason &&
          result.reason.status === 409),
    );
    setRelatedError(
      unexpected && unexpected.status === "rejected"
        ? getErrorMessage(unexpected.reason)
        : null,
    );
    setRelatedLoading(false);
  }, [documentId]);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const loaded = await documentsApi.get(documentId);
      setDocument(loaded);
      await loadRelated();
    } catch (caught) {
      setError(getErrorMessage(caught));
    } finally {
      setLoading(false);
    }
  }, [documentId, loadRelated]);

  useEffect(() => {
    // Loading a document detail is an external-system sync.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load]);

  const role: OrganizationRole =
    current && document && current.id === document.organization_id
      ? current.role
      : "viewer";
  const canEdit =
    document?.status === "review_required" && REVIEW_ROLES.has(role);
  const canRevalidate = role !== "viewer";

  async function saveInvoice(input: InvoiceUpdateInput) {
    const updated = await invoicesApi.update(documentId, input);
    setInvoice(updated);
    try {
      setValidation(await validationsApi.get(documentId));
    } catch {
      setValidation(null);
    }
  }

  async function reloadInvoice() {
    try {
      setInvoice(await invoicesApi.get(documentId));
      setValidation(await validationsApi.get(documentId));
      setRelatedError(null);
    } catch (caught) {
      setRelatedError(getErrorMessage(caught));
    }
  }

  async function revalidate() {
    setRevalidating(true);
    setValidationError(null);
    try {
      setValidation(await validationsApi.revalidate(documentId));
    } catch (caught) {
      setValidationError(getErrorMessage(caught));
    } finally {
      setRevalidating(false);
    }
  }

  async function perform(action: () => Promise<Document>) {
    setActionBusy(true);
    setActionError(null);
    try {
      const updated = await action();
      setDocument(updated);
      await loadRelated();
    } catch (caught) {
      setActionError(getErrorMessage(caught));
    } finally {
      setActionBusy(false);
    }
  }

  async function handleDelete() {
    if (
      !window.confirm(
        "Delete this document, its extracted data and stored file? This cannot be undone.",
      )
    ) {
      return;
    }
    setActionBusy(true);
    setActionError(null);
    try {
      await documentsApi.delete(documentId);
      router.replace("/documents");
    } catch (caught) {
      setActionError(getErrorMessage(caught));
      setActionBusy(false);
    }
  }

  if (loading) {
    return (
      <div className="flex items-center gap-3 text-sm text-muted-foreground">
        <Spinner /> Loading document…
      </div>
    );
  }

  if (error || !document) {
    return (
      <div className="mx-auto max-w-3xl space-y-4">
        <Button variant="outline" onClick={() => void load()}>
          <RefreshCw aria-hidden="true" /> Retry
        </Button>
        <Alert variant="destructive">
          <AlertDescription>{error ?? "Document not found."}</AlertDescription>
        </Alert>
        <Link className="text-sm text-primary underline" href="/documents">
          Back to documents
        </Link>
      </div>
    );
  }

  const openUrl = download?.url ?? null;
  const sourceUrl = download
    ? download.mode === "authenticated"
      ? `${download.url}?disposition=inline`
      : download.url
    : null;
  const currentOrgMismatch =
    current !== null && current.id !== document.organization_id;

  return (
    <div className="mx-auto max-w-7xl space-y-6">
      <div className="space-y-2">
        <Link
          href="/documents"
          className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft aria-hidden="true" className="h-4 w-4" /> Documents
        </Link>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-2xl font-semibold tracking-tight">
                {document.filename}
              </h1>
              <DocumentStatusBadge status={document.status} />
              <Badge variant="outline">Version {document.version}</Badge>
            </div>
            <p className="mt-1 text-sm text-muted-foreground">
              {document.mime_type} · {formatBytes(document.size_bytes)} ·{" "}
              {document.page_count} page
              {document.page_count === 1 ? "" : "s"} · Uploaded{" "}
              {formatDate(document.created_at)}
            </p>
          </div>
          <div className="flex gap-2">
            {role === "owner" || role === "admin" ? (
              <Button
                variant="destructive"
                onClick={() => void handleDelete()}
                disabled={actionBusy || current?.is_demo}
              >
                <Trash2 aria-hidden="true" /> Delete
              </Button>
            ) : null}
            <Button variant="outline" onClick={() => void load()}>
              <RefreshCw aria-hidden="true" /> Refresh
            </Button>
          </div>
        </div>
      </div>

      {currentOrgMismatch ? (
        <Alert>
          <AlertDescription>
            This document belongs to another organization. Switch to that
            organization in the header to edit or approve it.
          </AlertDescription>
        </Alert>
      ) : null}

      {relatedError ? (
        <Alert variant="destructive">
          <AlertDescription>{relatedError}</AlertDescription>
        </Alert>
      ) : null}

      <DocumentActions
        document={document}
        role={role}
        busy={actionBusy}
        error={actionError}
        onProcess={() => void perform(() => documentsApi.process(documentId))}
        onRetry={() => void perform(() => documentsApi.retry(documentId))}
        onSubmit={() =>
          void perform(() => reviewsApi.submit(documentId, document.version))
        }
        onApprove={(comment) =>
          void perform(() =>
            reviewsApi.approve(documentId, document.version, comment || undefined),
          )
        }
        onReject={(comment) =>
          void perform(() =>
            reviewsApi.reject(documentId, document.version, comment || undefined),
          )
        }
      />

      <div className="grid gap-6 xl:grid-cols-2">
        <Card className="flex min-h-[32rem] flex-col">
          <CardHeader className="flex-row items-start justify-between gap-3 space-y-0">
            <div>
              <CardTitle className="flex items-center gap-2">
                <FileText aria-hidden="true" className="h-5 w-5" />
                Source document
              </CardTitle>
              <CardDescription>
                Private preview of the uploaded file.
              </CardDescription>
            </div>
            {sourceUrl ? (
              <a
                href={openUrl ?? sourceUrl}
                target="_blank"
                rel="noreferrer"
                className={cn(buttonVariants({ variant: "outline", size: "sm" }))}
              >
                Open <ExternalLink aria-hidden="true" />
              </a>
            ) : null}
          </CardHeader>
          <CardContent className="flex-1">
            {sourceUrl ? (
              <iframe
                src={sourceUrl}
                title={`Source preview for ${document.filename}`}
                className="h-[30rem] w-full rounded-lg border bg-muted"
              />
            ) : (
              <p className="rounded-lg border bg-muted/40 p-4 text-sm text-muted-foreground">
                The source preview is unavailable. Try refreshing, or check
                that storage is configured.
              </p>
            )}
            {download?.mode === "authenticated" ? (
              <p className="mt-2 text-xs text-muted-foreground">
                Local storage mode: preview uses your authenticated session.
              </p>
            ) : null}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Extracted invoice</CardTitle>
            <CardDescription>
              {invoice
                ? `Version ${invoice.version}. Corrections are validated immediately.`
                : "No normalized invoice exists for this document yet."}
            </CardDescription>
          </CardHeader>
          <CardContent>
            {relatedLoading ? (
              <div className="space-y-2" aria-label="Loading invoice">
                <div className="h-10 animate-pulse rounded bg-muted" />
                <div className="h-10 animate-pulse rounded bg-muted" />
                <div className="h-32 animate-pulse rounded bg-muted" />
              </div>
            ) : invoice ? (
              <InvoiceEditor
                key={`${invoice.id}-${invoice.version}`}
                invoice={invoice}
                canEdit={canEdit}
                onSave={saveInvoice}
                onReload={() => void reloadInvoice()}
              />
            ) : (
              <p className="rounded-lg border bg-muted/40 p-4 text-sm text-muted-foreground">
                {document.status === "failed"
                  ? "Extraction failed. Retry processing from the actions above."
                  : "The invoice will appear after extraction completes."}
              </p>
            )}
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-6 xl:grid-cols-2">
        <ValidationPanel
          report={validation}
          canRevalidate={canRevalidate && invoice !== null}
          revalidating={revalidating}
          error={validationError}
          onRevalidate={() => void revalidate()}
        />
        <ProcessingHistory runs={runs} loading={relatedLoading} />
      </div>
    </div>
  );
}
