"use client";

import Link from "next/link";
import { ArrowRight, PlugZap, RefreshCw, Workflow } from "lucide-react";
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
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { executionsApi, getErrorMessage, integrationsApi } from "@/lib/api/client";
import type { Integration, WorkflowExecution } from "@/lib/api/types";

const MANAGEMENT_ROLES = new Set(["owner", "admin"]);

function formatDateTime(value: string | null): string {
  return value ? new Date(value).toLocaleString() : "Never";
}

export default function AutomationPage() {
  const { current, loading: organizationsLoading } = useOrganizations();
  const [integrations, setIntegrations] = useState<Integration[]>([]);
  const [executions, setExecutions] = useState<WorkflowExecution[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  const canManage = current ? MANAGEMENT_ROLES.has(current.role) : false;

  const load = useCallback(async () => {
    if (!current || !canManage) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const [integrationList, executionList] = await Promise.all([
        integrationsApi.list(current.id),
        executionsApi.list(current.id, { limit: 5 }),
      ]);
      setIntegrations(integrationList.items);
      setExecutions(executionList.items);
      setError(null);
    } catch (caught) {
      setError(getErrorMessage(caught));
    } finally {
      setLoading(false);
    }
  }, [canManage, current]);

  useEffect(() => {
    // Loading integrations and executions is an external-system sync.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load]);

  async function createIntegration(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!current) {
      return;
    }
    const form = event.currentTarget;
    const data = new FormData(form);
    setCreating(true);
    setError(null);
    try {
      await integrationsApi.create(current.id, {
        type: "n8n",
        name: String(data.get("name") ?? "").trim(),
        webhook_url: String(data.get("webhook_url") ?? "").trim(),
        signing_secret: String(data.get("signing_secret") ?? ""),
      });
      form.reset();
      await load();
    } catch (caught) {
      setError(getErrorMessage(caught));
    } finally {
      setCreating(false);
    }
  }

  async function testIntegration(integration: Integration) {
    if (!current) {
      return;
    }
    setBusyId(integration.id);
    setError(null);
    try {
      await integrationsApi.test(current.id, integration.id);
      await load();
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
        Create or select an organization to configure automation.
      </p>
    );
  }

  if (!canManage) {
    return (
      <Alert>
        <AlertDescription>
          Automation configuration is available to Owners and Admins.
        </AlertDescription>
      </Alert>
    );
  }

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <div>
        <p className="text-sm font-medium text-muted-foreground">Automation</p>
        <h1 className="text-3xl font-semibold tracking-tight">
          n8n integration
        </h1>
        <p className="text-sm text-muted-foreground">
          Approved invoices are delivered to n8n with a signed, idempotent event.
        </p>
      </div>

      {error ? (
        <Alert variant="destructive">
          <AlertDescription className="flex flex-wrap items-center gap-3">
            {error}
            <Button size="sm" variant="outline" onClick={() => void load()}>
              Retry
            </Button>
          </AlertDescription>
        </Alert>
      ) : null}

      {current.is_demo ? (
        <Alert>
          <AlertDescription>
            Integration configuration is disabled in the sandbox demo.
          </AlertDescription>
        </Alert>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-[1fr_1.2fr]">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <PlugZap aria-hidden="true" className="h-5 w-5" />
              Add integration
            </CardTitle>
            <CardDescription>
              The signing secret is encrypted at rest and never returned.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={createIntegration} className="space-y-4">
              <div className="space-y-1.5">
                <Label htmlFor="integration_name">Name</Label>
                <Input
                  id="integration_name"
                  name="name"
                  required
                  maxLength={100}
                  placeholder="Invoice sandbox"
                  disabled={current.is_demo}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="integration_webhook">Webhook URL</Label>
                <Input
                  id="integration_webhook"
                  name="webhook_url"
                  type="url"
                  required
                  placeholder="https://n8n.example.com/webhook/invoice-approved"
                  disabled={current.is_demo}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="integration_secret">Signing secret</Label>
                <Input
                  id="integration_secret"
                  name="signing_secret"
                  type="password"
                  required
                  minLength={16}
                  maxLength={200}
                  autoComplete="new-password"
                  placeholder="At least 16 characters"
                  disabled={current.is_demo}
                />
              </div>
              <Button
                type="submit"
                disabled={creating || current.is_demo}
              >
                {creating ? "Saving…" : "Save integration"}
              </Button>
            </form>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Workflow aria-hidden="true" className="h-5 w-5" />
              Configured integrations
            </CardTitle>
            <CardDescription>
              Secrets are masked; use Test connection to verify the endpoint.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {loading ? (
              <div className="h-20 animate-pulse rounded bg-muted" />
            ) : integrations.length === 0 ? (
              <p className="rounded-lg border bg-muted/40 p-4 text-sm text-muted-foreground">
                No integrations configured yet.
              </p>
            ) : (
              integrations.map((integration) => (
                <div
                  key={integration.id}
                  className="space-y-2 rounded-lg border p-3 text-sm"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium">{integration.name}</span>
                    <Badge variant="outline">{integration.status}</Badge>
                    <span className="ml-auto text-xs text-muted-foreground">
                      Last tested: {formatDateTime(integration.last_tested_at)}
                    </span>
                  </div>
                  <p className="font-mono text-xs text-muted-foreground">
                    {integration.webhook_url_masked}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    Secret: {integration.signing_secret_masked}
                  </p>
                  {integration.last_test_error ? (
                    <p className="text-xs text-destructive">
                      {integration.last_test_error}
                    </p>
                  ) : null}
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => void testIntegration(integration)}
                    disabled={busyId === integration.id || current.is_demo}
                  >
                    <RefreshCw
                      aria-hidden="true"
                      className={
                        busyId === integration.id ? "animate-spin" : undefined
                      }
                    />
                    {busyId === integration.id ? "Testing…" : "Test connection"}
                  </Button>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader className="flex-row items-start justify-between gap-4 space-y-0">
          <div>
            <CardTitle>Recent executions</CardTitle>
            <CardDescription>Latest signed deliveries to n8n.</CardDescription>
          </div>
          <Link
            href="/automation/executions"
            className="inline-flex items-center gap-1 text-sm font-medium text-primary underline-offset-4 hover:underline"
          >
            Full history <ArrowRight aria-hidden="true" className="h-4 w-4" />
          </Link>
        </CardHeader>
        <CardContent>
          {executions.length === 0 ? (
            <p className="rounded-lg border bg-muted/40 p-4 text-sm text-muted-foreground">
              No executions yet. Approved invoices appear here after delivery.
            </p>
          ) : (
            <ul className="divide-y rounded-lg border">
              {executions.map((execution) => (
                <li
                  key={execution.id}
                  className="flex flex-wrap items-center gap-2 px-3 py-2 text-sm"
                >
                  <Badge variant="outline">{execution.status}</Badge>
                  <span className="font-mono text-xs">
                    {execution.event_type}
                  </span>
                  <span className="min-w-0 flex-1 truncate text-xs text-muted-foreground">
                    {execution.integration_name ?? "No integration"}
                  </span>
                  <Link
                    href={`/documents/${execution.document_id}`}
                    className="text-xs font-medium text-primary underline-offset-4 hover:underline"
                  >
                    Document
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
