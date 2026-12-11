"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Spinner } from "@/components/ui/spinner";
import { authApi, getErrorMessage } from "@/lib/api/client";

type VerifyState = "verifying" | "success" | "error";

export function VerifyEmail({ token }: { token: string }) {
  const [state, setState] = useState<VerifyState>(
    token ? "verifying" : "error",
  );
  const [error, setError] = useState<string | null>(
    token ? null : "This verification link is missing its token.",
  );
  const started = useRef(false);

  useEffect(() => {
    if (started.current || !token) {
      return;
    }
    started.current = true;
    authApi
      .verifyEmail(token)
      .then(() => setState("success"))
      .catch((caught) => {
        setError(getErrorMessage(caught));
        setState("error");
      });
  }, [token]);

  if (state === "verifying") {
    return (
      <div className="flex items-center gap-3 text-sm text-muted-foreground">
        <Spinner />
        Verifying your email…
      </div>
    );
  }

  if (state === "success") {
    return (
      <div className="space-y-4">
        <Alert>
          <AlertDescription>
            Your email address is verified. You can continue in the workspace.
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
          {error ?? "This verification link is invalid or has expired."}
        </AlertDescription>
      </Alert>
      <Link
        href="/login"
        className="text-sm font-medium text-primary underline-offset-4 hover:underline"
      >
        Back to sign in
      </Link>
    </div>
  );
}
