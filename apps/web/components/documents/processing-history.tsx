"use client";

import { History } from "lucide-react";

import { DocumentStatusBadge } from "@/components/documents/document-status";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import type { ExtractionRun } from "@/lib/api/types";

function timestamp(value: string | null): string {
  if (!value) return "—";
  return new Date(value).toLocaleString();
}

interface ProcessingHistoryProps {
  runs: ExtractionRun[];
  loading: boolean;
}

export function ProcessingHistory({ runs, loading }: ProcessingHistoryProps) {
  return (
    <Card aria-busy={loading}>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <History aria-hidden="true" className="h-5 w-5" />
          Processing history
        </CardTitle>
        <CardDescription>
          Extraction attempts for this document, newest first.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {loading ? (
          <div className="space-y-2" aria-label="Loading processing history">
            <div className="h-12 animate-pulse rounded bg-muted" />
            <div className="h-12 animate-pulse rounded bg-muted" />
          </div>
        ) : runs.length === 0 ? (
          <p className="rounded-lg border bg-muted/40 p-3 text-sm text-muted-foreground">
            No extraction runs yet.
          </p>
        ) : (
          <ol className="space-y-2">
            {runs.map((run) => (
              <li key={run.id} className="rounded-lg border p-3 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <DocumentStatusBadge status={run.status} />
                  <span className="font-medium">
                    {run.provider} · {run.model}
                  </span>
                  <span className="text-xs text-muted-foreground">
                    {run.page_count} page{run.page_count === 1 ? "" : "s"}
                  </span>
                </div>
                <p className="mt-1 text-xs text-muted-foreground">
                  Started {timestamp(run.started_at)} · Finished{" "}
                  {timestamp(run.completed_at)}
                </p>
                {run.error_code ? (
                  <p className="mt-1 text-xs text-red-800">
                    {run.error_code}
                    {run.error_message ? `: ${run.error_message}` : ""}
                  </p>
                ) : null}
              </li>
            ))}
          </ol>
        )}
      </CardContent>
    </Card>
  );
}
