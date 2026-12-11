import { AcceptInvitation } from "@/components/invitations/accept-invitation";

export default async function AcceptInvitationPage({
  searchParams,
}: {
  searchParams: Promise<{ token?: string | string[] }>;
}) {
  const params = await searchParams;
  const token = typeof params.token === "string" ? params.token : "";

  return (
    <div className="space-y-8">
      <div className="space-y-2">
        <p className="text-sm font-medium text-muted-foreground">Invitation</p>
        <h2 className="text-2xl font-semibold tracking-tight">
          Join your team
        </h2>
        <p className="text-sm text-muted-foreground">
          Accept the invitation to add this organization to your account.
        </p>
      </div>

      <AcceptInvitation token={token} />
    </div>
  );
}
