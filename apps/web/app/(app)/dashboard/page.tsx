"use client";

import Link from "next/link";
import {
  ArrowRight,
  Building2,
  CheckCircle2,
  CircleDashed,
  ShieldCheck,
} from "lucide-react";

import { CreateOrganizationForm } from "@/components/organizations/create-organization-form";
import { useOrganizations } from "@/components/providers/organization-provider";
import { useSession } from "@/components/providers/session-provider";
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

const ROLE_LABELS: Record<string, string> = {
  owner: "Owner",
  admin: "Admin",
  reviewer: "Reviewer",
  approver: "Approver",
  viewer: "Viewer",
};

const FOUNDATION_ITEMS = [
  "Cookie sessions with CSRF protection",
  "Organizations, memberships and server-side roles",
  "PostgreSQL schema with versioned migrations",
];

const NEXT_ITEMS = [
  "Private invoice upload and extraction",
  "Deterministic validation and review",
  "Approval with audit and idempotent decisions",
  "Signed n8n automation and execution history",
];

export default function DashboardPage() {
  const { user } = useSession();
  const {
    organizations,
    current,
    loading,
    error,
    refresh,
    createOrganization,
  } = useOrganizations();

  return (
    <div className="mx-auto max-w-6xl space-y-8">
      <div className="flex flex-col gap-2">
        <p className="text-sm font-medium text-muted-foreground">Dashboard</p>
        <h1 className="text-3xl font-semibold tracking-tight">
          Welcome{user ? `, ${user.display_name}` : ""}
        </h1>
        <p className="max-w-2xl text-sm text-muted-foreground">
          Uploaded invoices are extracted, validated and ready for review.
          Open a document from the documents list to correct fields and approve
          it. No processing metrics are shown because none are measured yet.
        </p>
        <Link
          href="/documents"
          className="inline-flex w-fit items-center gap-1 text-sm font-medium text-primary underline-offset-4 hover:underline"
        >
          Open documents <ArrowRight aria-hidden="true" className="h-4 w-4" />
        </Link>
      </div>

      {error ? (
        <Alert variant="destructive">
          <AlertDescription className="flex flex-wrap items-center gap-3">
            {error}
            <Button variant="outline" size="sm" onClick={() => void refresh()}>
              Retry
            </Button>
          </AlertDescription>
        </Alert>
      ) : null}

      {loading ? (
        <Card aria-busy="true">
          <CardHeader>
            <div className="h-5 w-40 animate-pulse rounded bg-muted" />
            <div className="h-4 w-64 animate-pulse rounded bg-muted" />
          </CardHeader>
          <CardContent>
            <div className="h-20 animate-pulse rounded-lg bg-muted" />
          </CardContent>
        </Card>
      ) : null}

      {!loading && !current ? (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Building2 aria-hidden="true" className="h-5 w-5" />
              Create your first organization
            </CardTitle>
            <CardDescription>
              Organizations isolate documents, members and automation. You
              become the Owner of the organization you create.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <CreateOrganizationForm onCreate={createOrganization} />
          </CardContent>
        </Card>
      ) : null}

      {current ? (
        <div className="grid gap-6 lg:grid-cols-[1.4fr_1fr]">
          <Card>
            <CardHeader className="flex-row items-start justify-between gap-4 space-y-0">
              <div>
                <CardTitle className="flex items-center gap-2">
                  <Building2 aria-hidden="true" className="h-5 w-5" />
                  {current.name}
                </CardTitle>
                <CardDescription>
                  The active organization for this session.
                </CardDescription>
              </div>
              <Badge variant="outline">
                {ROLE_LABELS[current.role] ?? current.role}
              </Badge>
            </CardHeader>
            <CardContent className="grid gap-4 sm:grid-cols-3">
              <div>
                <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
                  Slug
                </p>
                <p className="mt-1 font-mono text-sm">{current.slug}</p>
              </div>
              <div>
                <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
                  Currency
                </p>
                <p className="mt-1 font-mono text-sm">
                  {current.default_currency}
                </p>
              </div>
              <div>
                <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
                  Your role
                </p>
                <p className="mt-1 text-sm">
                  {ROLE_LABELS[current.role] ?? current.role}
                </p>
              </div>
              {organizations.length > 1 ? (
                <p className="text-xs text-muted-foreground sm:col-span-3">
                  Use the organization selector in the header to switch. Access
                  is re-checked by the API on every request.
                </p>
              ) : null}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <ShieldCheck aria-hidden="true" className="h-5 w-5" />
                Security baseline
              </CardTitle>
              <CardDescription>
                Implemented and covered by backend tests.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              {FOUNDATION_ITEMS.map((item) => (
                <div key={item} className="flex gap-3 text-sm">
                  <CheckCircle2
                    aria-hidden="true"
                    className="mt-0.5 h-4 w-4 text-emerald-600"
                  />
                  <span>{item}</span>
                </div>
              ))}
            </CardContent>
          </Card>
        </div>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>Release 1 path</CardTitle>
          <CardDescription>
            Review workflow items below are available; automation is built in a
            later phase.
          </CardDescription>
        </CardHeader>
        <CardContent className="grid gap-3 sm:grid-cols-2">
          {NEXT_ITEMS.map((item, index) => {
            const done = index < 3;
            const Icon = done ? CheckCircle2 : CircleDashed;
            return (
              <div
                key={item}
                className="flex gap-3 rounded-lg border bg-muted/40 p-3 text-sm"
              >
                <Icon
                  aria-hidden="true"
                  className={
                    done
                      ? "mt-0.5 h-4 w-4 text-emerald-600"
                      : "mt-0.5 h-4 w-4 text-muted-foreground"
                  }
                />
                <span>{item}</span>
              </div>
            );
          })}
        </CardContent>
      </Card>

      <p className="flex items-center gap-2 text-xs text-muted-foreground">
        <ArrowRight aria-hidden="true" className="h-3.5 w-3.5" />
        Product status and limitations are documented in the repository README.
      </p>
    </div>
  );
}
