"use client";

import { useState, type FormEvent } from "react";

import { getErrorMessage } from "@/lib/api/client";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Spinner } from "@/components/ui/spinner";

interface CreateOrganizationFormProps {
  onCreate: (name: string) => Promise<unknown>;
}

export function CreateOrganizationForm({
  onCreate,
}: CreateOrganizationFormProps) {
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const name = String(form.get("name") ?? "").trim();
    if (!name) {
      setError("Enter an organization name.");
      return;
    }

    setPending(true);
    setError(null);
    try {
      await onCreate(name);
      event.currentTarget.reset();
    } catch (caught) {
      setError(getErrorMessage(caught));
    } finally {
      setPending(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      <div className="space-y-2">
        <Label htmlFor="organization-name">Organization name</Label>
        <Input
          id="organization-name"
          name="name"
          placeholder="Acme Supplies Ltd"
          required
          maxLength={200}
        />
      </div>

      {error ? (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      ) : null}

      <Button type="submit" disabled={pending} aria-busy={pending}>
        {pending ? <Spinner /> : null}
        {pending ? "Creating…" : "Create organization"}
      </Button>
    </form>
  );
}
