"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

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
import { authApi, getErrorMessage } from "@/lib/api/client";

export default function SecuritySettingsPage() {
  const { user, logoutAll } = useSession();
  const router = useRouter();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  async function signOutEverywhere() {
    setPending(true);
    setError(null);
    try {
      await logoutAll();
      router.replace("/login");
    } catch (caught) {
      setError(getErrorMessage(caught));
      setPending(false);
    }
  }

  async function resendVerification() {
    setError(null);
    try {
      const result = await authApi.resendVerification();
      setMessage(result.message);
    } catch (caught) {
      setError(getErrorMessage(caught));
    }
  }

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>Email verification</CardTitle>
          <CardDescription>
            Verified addresses are required for password recovery.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap items-center gap-3">
          <Badge variant={user?.email_verified_at ? "success" : "warning"}>
            {user?.email_verified_at ? "Verified" : "Not verified"}
          </Badge>
          {user?.email_verified_at ? null : (
            <Button
              variant="outline"
              size="sm"
              onClick={() => void resendVerification()}
            >
              Resend verification email
            </Button>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Sessions</CardTitle>
          <CardDescription>
            Session cookies are HttpOnly, SameSite=Lax and CSRF protected.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <p className="text-sm text-muted-foreground">
            Signing out everywhere revokes every active session for this
            account.
          </p>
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
          <Button
            variant="destructive"
            onClick={() => void signOutEverywhere()}
            disabled={pending}
          >
            {pending ? "Signing out…" : "Sign out of all sessions"}
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}
