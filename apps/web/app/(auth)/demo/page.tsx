"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { FlaskConical, ShieldCheck } from "lucide-react";

import { useSession } from "@/components/providers/session-provider";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { demoApi, getErrorMessage } from "@/lib/api/client";

export default function DemoPage() {
  const router = useRouter();
  const { refresh } = useSession();
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleStart() {
    setStarting(true);
    setError(null);
    try {
      await demoApi.start();
      await refresh();
      router.replace("/documents");
    } catch (caught) {
      setError(getErrorMessage(caught));
      setStarting(false);
    }
  }

  return (
    <div className="space-y-8">
      <div className="space-y-2">
        <p className="text-sm font-medium text-muted-foreground">Public demo</p>
        <h2 className="text-2xl font-semibold tracking-tight">
          Explore a prepared invoice workflow
        </h2>
        <p className="text-sm text-muted-foreground">
          A one-hour isolated sandbox with three fictional invoices: clean,
          missing a required field, and an arithmetic discrepancy.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <FlaskConical aria-hidden="true" className="h-5 w-5" />
            Sandbox rules
          </CardTitle>
          <CardDescription>
            The demo runs the real review and approval code against prepared
            data.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3 text-sm">
          <div className="flex gap-3">
            <ShieldCheck
              aria-hidden="true"
              className="mt-0.5 h-4 w-4 text-emerald-600"
            />
            <span>No real customer data, emails, payments or webhooks.</span>
          </div>
          <div className="flex gap-3">
            <ShieldCheck
              aria-hidden="true"
              className="mt-0.5 h-4 w-4 text-emerald-600"
            />
            <span>Uploads and live AI processing are disabled.</span>
          </div>
          <div className="flex gap-3">
            <ShieldCheck
              aria-hidden="true"
              className="mt-0.5 h-4 w-4 text-emerald-600"
            />
            <span>
              The workspace expires after one hour and is cleaned up
              automatically.
            </span>
          </div>
        </CardContent>
      </Card>

      {error ? (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      ) : null}

      <div className="flex flex-col gap-3">
        <Button onClick={() => void handleStart()} disabled={starting}>
          {starting ? "Creating sandbox…" : "Start sandbox demo"}
        </Button>
        <p className="text-center text-sm text-muted-foreground">
          <Link
            href="/login"
            className="font-medium text-primary underline-offset-4 hover:underline"
          >
            Back to sign in
          </Link>
        </p>
      </div>
    </div>
  );
}
