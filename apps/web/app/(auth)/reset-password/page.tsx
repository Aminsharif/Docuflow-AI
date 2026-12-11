import { ResetPasswordForm } from "@/components/auth/reset-password-form";

export default async function ResetPasswordPage({
  searchParams,
}: {
  searchParams: Promise<{ token?: string | string[] }>;
}) {
  const params = await searchParams;
  const token = typeof params.token === "string" ? params.token : "";

  return (
    <div className="space-y-8">
      <div className="space-y-2">
        <p className="text-sm font-medium text-muted-foreground">
          Account recovery
        </p>
        <h2 className="text-2xl font-semibold tracking-tight">
          Choose a new password
        </h2>
        <p className="text-sm text-muted-foreground">
          This link can be used once and expires shortly after it is requested.
        </p>
      </div>

      <ResetPasswordForm token={token} />
    </div>
  );
}
