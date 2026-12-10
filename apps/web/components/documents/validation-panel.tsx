"use client";

import { RefreshCw, ShieldCheck } from "lucide-react";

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
import type { ValidationFinding, ValidationReport } from "@/lib/api/types";

function severityVariant(
  severity: string,
): "destructive" | "warning" | "secondary" | "outline" {
  if (severity === "error") return "destructive";
  if (severity === "warning") return "warning";
  if (severity === "info") return "secondary";
  return "outline";
}

function Finding({ finding }: { finding: ValidationFinding }) {
  return (
    <li className="space-y-1 rounded-lg border p-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant={severityVariant(finding.severity)}>
          {finding.severity}
        </Badge>
        <span className="font-mono text-xs text-muted-foreground">
          {finding.rule_code}
        </span>
        {finding.field_path ? (
          <span className="text-xs text-muted-foreground">
            {finding.field_path}
          </span>
        ) : null}
      </div>
      <p className="text-sm">{finding.message}</p>
      {finding.expected !== null || finding.actual !== null ? (
        <p className="text-xs text-muted-foreground">
          {finding.expected !== null ? `Expected: ${finding.expected}` : null}
          {finding.expected !== null && finding.actual !== null ? " · " : null}
          {finding.actual !== null ? `Actual: ${finding.actual}` : null}
        </p>
      ) : null}
    </li>
  );
}

interface ValidationPanelProps {
  report: ValidationReport | null;
  canRevalidate: boolean;
  revalidating: boolean;
  error: string | null;
  onRevalidate: () => void;
}

export function ValidationPanel({
  report,
  canRevalidate,
  revalidating,
  error,
  onRevalidate,
}: ValidationPanelProps) {
  return (
    <Card aria-busy={revalidating}>
      <CardHeader className="flex-row items-start justify-between gap-4 space-y-0">
        <div>
          <CardTitle className="flex items-center gap-2">
            <ShieldCheck aria-hidden="true" className="h-5 w-5" />
            Validation
          </CardTitle>
          <CardDescription>
            Deterministic checks over the saved invoice.
          </CardDescription>
        </div>
        <Button
          variant="outline"
          size="sm"
          onClick={onRevalidate}
          disabled={!canRevalidate || revalidating || report === null}
        >
          <RefreshCw aria-hidden="true" />
          {revalidating ? "Checking…" : "Revalidate"}
        </Button>
      </CardHeader>
      <CardContent className="space-y-3">
        {error ? (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        ) : null}

        {report === null ? (
          <p className="rounded-lg border bg-muted/40 p-3 text-sm text-muted-foreground">
            Validation results are not available yet.
          </p>
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <Badge variant={report.error_count > 0 ? "destructive" : "muted"}>
                {report.error_count} errors
              </Badge>
              <Badge
                variant={report.warning_count > 0 ? "warning" : "muted"}
              >
                {report.warning_count} warnings
              </Badge>
              <Badge variant="muted">{report.info_count} info</Badge>
              <span className="text-xs text-muted-foreground">
                Invoice version {report.invoice_version}
              </span>
            </div>

            {report.findings.length === 0 ? (
              <p className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-900">
                No findings. All validation checks passed.
              </p>
            ) : (
              <ul className="space-y-2">
                {report.findings.map((finding, index) => (
                  <Finding
                    key={`${finding.rule_code}-${finding.field_path ?? ""}-${index}`}
                    finding={finding}
                  />
                ))}
              </ul>
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}
