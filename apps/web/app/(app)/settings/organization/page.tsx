"use client";

import { useState, type FormEvent } from "react";

import {
  useOrganizations,
} from "@/components/providers/organization-provider";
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
import { Label } from "@/components/ui/label";
import { getErrorMessage, organizationsApi } from "@/lib/api/client";

const MANAGE_ROLES = new Set(["owner", "admin"]);

export default function OrganizationSettingsPage() {
  const { current, loading, refresh } = useOrganizations();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!current) {
      return;
    }
    const form = new FormData(event.currentTarget);
    setPending(true);
    setError(null);
    setMessage(null);
    try {
      await organizationsApi.update(current.id, {
        name: String(form.get("name") ?? "").trim(),
        default_currency: String(form.get("default_currency") ?? "").trim(),
      });
      await refresh();
      setMessage("Organization updated.");
    } catch (caught) {
      setError(getErrorMessage(caught));
    } finally {
      setPending(false);
    }
  }

  if (loading) {
    return <p className="text-sm text-muted-foreground">Loading organization…</p>;
  }

  if (!current) {
    return (
      <p className="text-sm text-muted-foreground">
        Create or select an organization first.
      </p>
    );
  }

  const canManage = MANAGE_ROLES.has(current.role);

  return (
    <Card>
      <CardHeader>
        <CardTitle>Organization</CardTitle>
        <CardDescription>
          Tenant name and default currency used by validation rules.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={handleSubmit} className="max-w-md space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="name">Name</Label>
            <Input
              id="name"
              name="name"
              defaultValue={current.name}
              minLength={1}
              maxLength={200}
              disabled={!canManage}
              required
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="default_currency">Default currency</Label>
            <Input
              id="default_currency"
              name="default_currency"
              defaultValue={current.default_currency}
              pattern="[A-Z]{3}"
              maxLength={3}
              disabled={!canManage}
              required
            />
            <p className="text-xs text-muted-foreground">
              Three-letter ISO 4217 code, for example USD or EUR.
            </p>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="slug">Slug</Label>
            <Input id="slug" value={current.slug} readOnly className="bg-muted" />
          </div>
          {!canManage ? (
            <Alert>
              <AlertDescription>
                Only Owners and Admins can change organization settings.
              </AlertDescription>
            </Alert>
          ) : null}
          {error ? (
            <Alert variant="destructive">
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          ) : null}
          {message ? (
            <Alert>
              <AlertDescription>{message}</AlertDescription>
            </Alert>
          ) : null}
          <Button type="submit" disabled={pending || !canManage}>
            {pending ? "Saving…" : "Save organization"}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
