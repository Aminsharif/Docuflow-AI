"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { useSession } from "@/components/providers/session-provider";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Spinner } from "@/components/ui/spinner";
import { getErrorMessage, invitationsApi } from "@/lib/api/client";

type AcceptState = "waiting" | "accepting" | "success" | "error";

export function AcceptInvitation({ token }: { token: string }) {
  const { user, loading } = useSession();
  const [state, setState] = useState<AcceptState>("waiting");
  const [error, setError] = useState<string | null>(null);
  const [organizationName, setOrganizationName] = useState<string | null>(null);
  const started = useRef(false);

  useEffect(() => {
    if (started.current || !user || !token) {
      return;
    }
    started.current = true;
    invitationsApi
      .accept(token)
      .then((result) => {
        setOrganizationName(result.organization_name);
        setState("success");
      })
      .catch((caught) => {
        setError(getErrorMessage(caught));
        setState("error");
      });
  }, [token, user]);

  if (!token) {
    return (
      <Alert variant="destructive">
        <AlertDescription>
          This invitation link is missing its token.
        </AlertDescription>
      </Alert>
    );
  }

  if (loading) {
    return (
      <div className="flex items-center gap-3 text-sm text-muted-foreground">
        <Spinner /> Loading your session…
      </div>
    );
  }

  if (!user) {
    return (
      <div className="space-y-4">
        <Alert>
          <AlertDescription>
            Sign in or create an account with the email address that received
            the invitation, then reopen the link.
          </AlertDescription>
        </Alert>
        <div className="flex gap-4 text-sm">
          <Link
            href="/login"
            className="font-medium text-primary underline-offset-4 hover:underline"
          >
            Sign in
          </Link>
          <Link
            href="/register"
            className="font-medium text-primary underline-offset-4 hover:underline"
          >
            Create an account
          </Link>
        </div>
      </div>
    );
  }

  if (state === "waiting" || state === "accepting") {
    return (
      <div className="flex items-center gap-3 text-sm text-muted-foreground">
        <Spinner /> Accepting the invitation…
      </div>
    );
  }

  if (state === "success") {
    return (
      <div className="space-y-4">
        <Alert>
          <AlertDescription>
            You joined {organizationName ?? "the organization"}. Use the
            organization switcher in the header if you belong to more than one.
          </AlertDescription>
        </Alert>
        <Link
          href="/dashboard"
          className="inline-flex text-sm font-medium text-primary underline-offset-4 hover:underline"
        >
          Open dashboard
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <Alert variant="destructive">
        <AlertDescription>
          {error ?? "This invitation is invalid or has expired."}
        </AlertDescription>
      </Alert>
      <Link
        href="/dashboard"
        className="text-sm font-medium text-primary underline-offset-4 hover:underline"
      >
        Back to dashboard
      </Link>
    </div>
  );
}
