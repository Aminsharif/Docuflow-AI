"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";

import { LoginForm, type LoginValues } from "@/components/auth/login-form";
import { useSession } from "@/components/providers/session-provider";
import { authApi } from "@/lib/api/client";

export default function LoginPage() {
  const router = useRouter();
  const { refresh } = useSession();

  async function handleLogin(values: LoginValues) {
    await authApi.login(values);
    await refresh();
    router.replace("/dashboard");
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
        No account yet?{" "}
        <Link
          href="/register"
          className="font-medium text-primary underline-offset-4 hover:underline"
        >
          Create an account
        </Link>
      </p>
    </div>
  );
}
