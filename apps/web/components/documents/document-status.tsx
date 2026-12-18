import { Badge } from "@/components/ui/badge";

const STATUS_LABELS: Record<string, string> = {
  uploaded: "Uploaded",
  queued: "Queued",
  running: "Running",
  processing: "Processing",
  succeeded: "Succeeded",
  review_required: "Review required",
  pending_approval: "Pending approval",
  approved: "Approved",
  rejected: "Rejected",
  failed: "Failed",
  automation_pending: "Automation pending",
  automation_failed: "Automation failed",
  completed: "Completed",
  deleting: "Deleting",
};

type StatusVariant = "default" | "secondary" | "outline" | "muted" | "success" | "warning" | "destructive";

const STATUS_VARIANTS: Record<string, StatusVariant> = {
  uploaded: "secondary",
  queued: "secondary",
  running: "secondary",
  processing: "secondary",
  succeeded: "success",
  review_required: "warning",
  pending_approval: "warning",
  approved: "success",
  completed: "success",
  rejected: "destructive",
  failed: "destructive",
  automation_failed: "destructive",
  automation_pending: "secondary",
  deleting: "muted",
};

export function statusLabel(status: string): string {
  return STATUS_LABELS[status] ?? status;
}

export function statusVariant(status: string): StatusVariant {
  return STATUS_VARIANTS[status] ?? "outline";
}

export function DocumentStatusBadge({ status }: { status: string }) {
  return <Badge variant={statusVariant(status)}>{statusLabel(status)}</Badge>;
}
