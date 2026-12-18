"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";

import { LoginForm, type LoginValues } from "@/components/auth/login-form";
import { useSession } from "@/components/providers/session-provider";
import { authApi } from "@/lib/api/client";
import { safeReturnPath } from "@/lib/navigation";

export default function LoginPage() {
  const router = useRouter();
  const { refresh } = useSession();

  async function handleLogin(values: LoginValues) {
    await authApi.login(values);
    await refresh();
    const next = new URLSearchParams(window.location.search).get("next");
    router.replace(safeReturnPath(next));
  }

  return (
    <div className="space-y-8">
      <div className="space-y-2">
        <p className="text-sm font-medium text-muted-foreground">
          Welcome back
        </p>
        <h2 className="text-2xl font-semibold tracking-tight">
          Sign in to your workspace
        </h2>
        <p className="text-sm text-muted-foreground">
          Use the account you registered with. Sessions are stored in a secure
          HttpOnly cookie.
        </p>
      </div>

      <LoginForm onSubmit={handleLogin} />

      <p className="text-sm text-muted-foreground">
        <Link
          href="/forgot-password"
          className="font-medium text-primary underline-offset-4 hover:underline"
        >
          Forgot your password?
        </Link>
      </p>

      <p className="text-sm text-muted-foreground">
        No account yet?{" "}
        <Link
          href="/register"
          className="font-medium text-primary underline-offset-4 hover:underline"
        >
          Create an account
        </Link>
      </p>

      <div className="rounded-lg border bg-muted/40 p-4 text-sm">
        <p className="font-medium">Want a quick tour?</p>
        <p className="mt-1 text-muted-foreground">
          Open a fictional, isolated workspace without registering.
        </p>
        <Link
          href="/demo"
          className="mt-2 inline-flex font-medium text-primary underline-offset-4 hover:underline"
        >
          Start the sandbox demo
        </Link>
      </div>
    </div>
  );
}
