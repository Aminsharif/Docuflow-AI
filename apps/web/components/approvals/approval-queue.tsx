"use client";

import Link from "next/link";
import { Check, FileText, X } from "lucide-react";
import { useState } from "react";

import { DocumentStatusBadge } from "@/components/documents/document-status";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import type { ApprovalQueueItem } from "@/lib/api/types";
import { cn } from "@/lib/utils";

function formatSubmitted(value: string): string {
  return new Date(value).toLocaleString();
}

function ApprovalCard({
  item,
  busy,
  onApprove,
  onReject,
}: {
  item: ApprovalQueueItem;
  busy: boolean;
  onApprove: (comment: string) => void;
  onReject: (comment: string) => void;
}) {
  const [comment, setComment] = useState("");

  return (
    <li className="space-y-3 rounded-xl border bg-card p-4 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <FileText
              aria-hidden="true"
              className="h-4 w-4 text-muted-foreground"
            />
            <Link
              href={`/documents/${item.document_id}`}
              className="truncate text-sm font-semibold hover:underline"
            >
              {item.filename}
            </Link>
            <DocumentStatusBadge status={item.status} />
          </div>
          <p className="mt-1 text-sm text-muted-foreground">
            {item.vendor_name ?? "Unknown vendor"} ·{" "}
            {item.invoice_number ?? "No invoice number"} ·{" "}
            {item.currency ?? ""} {item.total ?? "—"}
          </p>
          <p className="text-xs text-muted-foreground">
            Submitted {formatSubmitted(item.submitted_at)} · Document version{" "}
            {item.document_version} · Invoice version {item.invoice_version}
          </p>
        </div>
        <Link
          href={`/documents/${item.document_id}`}
          className={cn(buttonVariants({ variant: "outline", size: "sm" }))}
        >
          Review
        </Link>
      </div>

      <div className="space-y-1.5">
        <label
          htmlFor={`comment-${item.document_id}`}
          className="text-xs font-medium text-muted-foreground"
        >
          Decision comment (optional)
        </label>
        <Textarea
          id={`comment-${item.document_id}`}
          value={comment}
          onChange={(event) => setComment(event.target.value)}
          maxLength={2000}
          disabled={busy}
          placeholder="Add context for this decision"
          className="min-h-16"
        />
      </div>

      <div className="flex flex-wrap gap-2">
        <Button
          size="sm"
          onClick={() => {
            onApprove(comment.trim());
            setComment("");
          }}
          disabled={busy}
        >
          <Check aria-hidden="true" /> Approve
        </Button>
        <Button
          size="sm"
          variant="destructive"
          onClick={() => {
            onReject(comment.trim());
            setComment("");
          }}
          disabled={busy}
        >
          <X aria-hidden="true" /> Reject
        </Button>
      </div>
    </li>
  );
}

interface ApprovalQueueProps {
  items: ApprovalQueueItem[];
  busyDocumentId: string | null;
  error: string | null;
  onApprove: (item: ApprovalQueueItem, comment: string) => void;
  onReject: (item: ApprovalQueueItem, comment: string) => void;
}

export function ApprovalQueue({
  items,
  busyDocumentId,
  error,
  onApprove,
  onReject,
}: ApprovalQueueProps) {
  return (
    <div className="space-y-3">
      {error ? (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      ) : null}

      {items.length === 0 ? (
        <p className="rounded-lg border bg-muted/40 p-4 text-sm text-muted-foreground">
          No documents match this queue and filter.
        </p>
      ) : (
        <ul className="space-y-3">
          {items.map((item) => (
            <ApprovalCard
              key={item.document_id}
              item={item}
              busy={busyDocumentId === item.document_id}
              onApprove={(comment) => onApprove(item, comment)}
              onReject={(comment) => onReject(item, comment)}
            />
          ))}
        </ul>
      )}
    </div>
  );
}
