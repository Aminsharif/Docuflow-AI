"use client";

import Link from "next/link";
import { Activity, FileText } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import type { AuditLogItem } from "@/lib/api/types";

const ACTION_LABELS: Record<string, string> = {
  "document.submitted_for_approval": "Submitted for approval",
  "document.approved": "Approved",
  "document.rejected": "Rejected",
  "workflow.retry_requested": "Workflow retry requested",
};

function actionLabel(action: string): string {
  return ACTION_LABELS[action] ?? action;
}

function actionVariant(
  action: string,
): "success" | "destructive" | "secondary" | "warning" | "outline" {
  if (action === "document.approved") return "success";
  if (action === "document.rejected") return "destructive";
  if (action === "document.submitted_for_approval") return "secondary";
  if (action === "workflow.retry_requested") return "warning";
  return "outline";
}

export function ActivityTimeline({ items }: { items: AuditLogItem[] }) {
  if (items.length === 0) {
    return (
      <p className="rounded-lg border bg-muted/40 p-4 text-sm text-muted-foreground">
        No audit events match this filter.
      </p>
    );
  }

  return (
    <ol className="relative space-y-4 border-l pl-5">
      {items.map((item) => {
        const comment =
          typeof item.metadata.comment === "string"
            ? item.metadata.comment
            : null;
        return (
          <li key={item.id} className="space-y-1">
            <span
              aria-hidden="true"
              className="absolute -left-[7px] mt-1.5 h-3 w-3 rounded-full border-2 border-background bg-primary"
            />
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant={actionVariant(item.action)}>
                {actionLabel(item.action)}
              </Badge>
              <span className="text-sm font-medium">
                {item.actor_name ?? item.actor_email ?? "System"}
              </span>
              <span className="text-xs text-muted-foreground">
                {new Date(item.created_at).toLocaleString()}
              </span>
            </div>
            <p className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
              <Activity aria-hidden="true" className="h-3.5 w-3.5" />
              <span className="font-mono">{item.action}</span>
              {item.resource_type === "document" && item.resource_id ? (
                <Link
                  href={`/documents/${item.resource_id}`}
                  className="inline-flex items-center gap-1 text-primary hover:underline"
                >
                  <FileText aria-hidden="true" className="h-3.5 w-3.5" />
                  Document
                </Link>
              ) : null}
              {item.actor_email ? <span>{item.actor_email}</span> : null}
            </p>
            {comment ? (
              <p className="rounded-lg border bg-muted/40 p-2 text-sm">
                “{comment}”
              </p>
            ) : null}
          </li>
        );
      })}
    </ol>
  );
}
