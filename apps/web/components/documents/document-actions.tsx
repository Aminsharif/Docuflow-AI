"use client";

import { Check, Play, RotateCw, Send, X } from "lucide-react";
import { useState } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import type { Document, OrganizationRole } from "@/lib/api/types";

const REVIEW_ROLES = new Set<OrganizationRole>([
  "owner",
  "admin",
  "reviewer",
]);
const DECIDE_ROLES = new Set<OrganizationRole>([
  "owner",
  "admin",
  "approver",
]);
const PROCESS_ROLES = new Set<OrganizationRole>([
  "owner",
  "admin",
  "reviewer",
  "approver",
]);

interface DocumentActionsProps {
  document: Document;
  role: OrganizationRole;
  busy: boolean;
  error: string | null;
  onProcess: () => void;
  onRetry: () => void;
  onSubmit: () => void;
  onApprove: (comment: string) => void;
  onReject: (comment: string) => void;
}

export function DocumentActions({
  document,
  role,
  busy,
  error,
  onProcess,
  onRetry,
  onSubmit,
  onApprove,
  onReject,
}: DocumentActionsProps) {
  const [comment, setComment] = useState("");
  const canReview = REVIEW_ROLES.has(role);
  const canDecide = DECIDE_ROLES.has(role);
  const canProcess = PROCESS_ROLES.has(role);
  const canSubmit = document.status === "review_required" && canReview;
  const canApprove = document.status === "pending_approval" && canDecide;
  const canReject =
    (document.status === "review_required" ||
      document.status === "pending_approval") &&
    canDecide;

  const hasActions =
    (document.status === "uploaded" && canProcess) ||
    (document.status === "failed" && canProcess) ||
    canSubmit ||
    canApprove ||
    canReject;

  function approve() {
    if (!comment.trim()) {
      onApprove("");
    } else {
      onApprove(comment.trim());
    }
  }

  function reject() {
    onReject(comment.trim());
  }

  return (
    <div className="space-y-3 rounded-xl border bg-card p-4 shadow-sm">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-medium">Actions</span>
        <Badge variant="outline">Version {document.version}</Badge>
      </div>

      {error ? (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      ) : null}

      <div className="flex flex-wrap items-center gap-2">
        {document.status === "uploaded" && canProcess ? (
          <Button onClick={onProcess} disabled={busy}>
            <Play aria-hidden="true" /> Queue processing
          </Button>
        ) : null}

        {document.status === "failed" && canProcess ? (
          <Button onClick={onRetry} disabled={busy}>
            <RotateCw aria-hidden="true" /> Retry processing
          </Button>
        ) : null}

        {canSubmit ? (
          <Button onClick={onSubmit} disabled={busy}>
            <Send aria-hidden="true" /> Submit for approval
          </Button>
        ) : null}

        {canApprove ? (
          <Button onClick={approve} disabled={busy}>
            <Check aria-hidden="true" /> Approve
          </Button>
        ) : null}

        {canReject ? (
          <Button variant="destructive" onClick={reject} disabled={busy}>
            <X aria-hidden="true" /> Reject
          </Button>
        ) : null}

        {!hasActions ? (
          <p className="text-sm text-muted-foreground">
            No review actions are available for your role in this state.
          </p>
        ) : null}
      </div>

      {canApprove || canReject ? (
        <div className="space-y-1.5">
          <label
            htmlFor="decision_comment"
            className="text-sm font-medium"
          >
            Decision comment (optional)
          </label>
          <Textarea
            id="decision_comment"
            value={comment}
            onChange={(event) => setComment(event.target.value)}
            maxLength={2000}
            disabled={busy}
            placeholder="Add context for this decision"
          />
        </div>
      ) : null}

      {busy ? (
        <p className="text-xs text-muted-foreground" role="status">
          Applying action…
        </p>
      ) : null}
    </div>
  );
}
