"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";

import {
  RegisterForm,
  type RegisterValues,
} from "@/components/auth/register-form";
import { useSession } from "@/components/providers/session-provider";
import { authApi } from "@/lib/api/client";

export default function RegisterPage() {
  const router = useRouter();
  const { refresh } = useSession();

  async function handleRegister(values: RegisterValues) {
    await authApi.register(values);
    await refresh();
    router.replace("/dashboard");
  }

  return (
    <div className="space-y-8">
      <div className="space-y-2">
        <p className="text-sm font-medium text-muted-foreground">Get started</p>
        <h2 className="text-2xl font-semibold tracking-tight">
          Create your workspace
        </h2>
        <p className="text-sm text-muted-foreground">
          After registration you can create an organization and invite teammates
          in a later phase.
        </p>
      </div>

      <RegisterForm onSubmit={handleRegister} />

      <p className="text-sm text-muted-foreground">
        Already registered?{" "}
        <Link
          href="/login"
          className="font-medium text-primary underline-offset-4 hover:underline"
        >
          Sign in
        </Link>
      </p>
    </div>
  );
}
