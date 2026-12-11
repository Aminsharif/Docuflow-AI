import { VerifyEmail } from "@/components/auth/verify-email";

export default async function VerifyEmailPage({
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
          Email verification
        </p>
        <h2 className="text-2xl font-semibold tracking-tight">
          Confirm your email
        </h2>
        <p className="text-sm text-muted-foreground">
          Verification keeps account recovery and notifications working.
        </p>
      </div>

      <VerifyEmail token={token} />
    </div>
  );
}
