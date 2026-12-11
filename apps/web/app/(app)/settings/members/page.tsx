"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";

import { useOrganizations } from "@/components/providers/organization-provider";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import {
  getErrorMessage,
  invitationsApi,
  organizationsApi,
} from "@/lib/api/client";
import type { Invitation, Member } from "@/lib/api/types";

const MANAGE_ROLES = new Set(["owner", "admin"]);
const INVITABLE = ["admin", "reviewer", "approver", "viewer"];

function formatDate(value: string | null): string {
  return value ? new Date(value).toLocaleDateString() : "—";
}

export default function MembersSettingsPage() {
  const { current, loading: organizationsLoading } = useOrganizations();
  const [members, setMembers] = useState<Member[]>([]);
  const [invitations, setInvitations] = useState<Invitation[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyUser, setBusyUser] = useState<string | null>(null);
  const [inviting, setInviting] = useState(false);

  const canManage = current ? MANAGE_ROLES.has(current.role) : false;

  const load = useCallback(async () => {
    if (!current) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const [memberList, invitationList] = await Promise.all([
        organizationsApi.members(current.id, { limit: 100 }),
        canManage
          ? invitationsApi.list(current.id)
          : Promise.resolve({ items: [] }),
      ]);
      setMembers(memberList.items);
      setInvitations(invitationList.items);
      setError(null);
    } catch (caught) {
      setError(getErrorMessage(caught));
    } finally {
      setLoading(false);
    }
  }, [canManage, current]);

  useEffect(() => {
    // Loading members is an external-system sync.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load]);

  async function changeRole(userId: string, role: string) {
    if (!current) {
      return;
    }
    setBusyUser(userId);
    setError(null);
    try {
      await organizationsApi.updateMemberRole(current.id, userId, role);
      await load();
    } catch (caught) {
      setError(getErrorMessage(caught));
    } finally {
      setBusyUser(null);
    }
  }

  async function removeMember(member: Member) {
    if (!current) {
      return;
    }
    if (
      !window.confirm(
        `Remove ${member.display_name} (${member.email}) from this organization?`,
      )
    ) {
      return;
    }
    setBusyUser(member.user_id);
    setError(null);
    try {
      await organizationsApi.removeMember(current.id, member.user_id);
      await load();
    } catch (caught) {
      setError(getErrorMessage(caught));
    } finally {
      setBusyUser(null);
    }
  }

  async function invite(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!current) {
      return;
    }
    const form = event.currentTarget;
    const data = new FormData(form);
    setInviting(true);
    setError(null);
    try {
      await invitationsApi.create(current.id, {
        email: String(data.get("email") ?? "").trim(),
        role: String(data.get("role") ?? "reviewer") as
          | "admin"
          | "reviewer"
          | "approver"
          | "viewer",
      });
      form.reset();
      await load();
    } catch (caught) {
      setError(getErrorMessage(caught));
    } finally {
      setInviting(false);
    }
  }

  async function revoke(invitation: Invitation) {
    if (!current) {
      return;
    }
    setBusyUser(invitation.id);
    setError(null);
    try {
      await invitationsApi.revoke(current.id, invitation.id);
      await load();
    } catch (caught) {
      setError(getErrorMessage(caught));
    } finally {
      setBusyUser(null);
    }
  }

  if (organizationsLoading) {
    return <p className="text-sm text-muted-foreground">Loading workspace…</p>;
  }

  if (!current) {
    return (
      <p className="text-sm text-muted-foreground">
        Create or select an organization first.
      </p>
    );
  }

  return (
    <div className="space-y-6">
      {error ? (
        <Alert variant="destructive">
          <AlertDescription className="flex flex-wrap items-center gap-3">
            {error}
            <Button size="sm" variant="outline" onClick={() => void load()}>
              Retry
            </Button>
          </AlertDescription>
        </Alert>
      ) : null}

      {canManage ? (
        <Card>
          <CardHeader>
            <CardTitle>Invite a teammate</CardTitle>
            <CardDescription>
              The invitation link is single-use, expires automatically and must
              be accepted with the same email address.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={invite} className="flex flex-wrap items-end gap-3">
              <div className="min-w-56 flex-1 space-y-1.5">
                <Label htmlFor="invite_email">Email</Label>
                <Input
                  id="invite_email"
                  name="email"
                  type="email"
                  required
                  placeholder="teammate@company.com"
                  disabled={current.is_demo}
                />
              </div>
              <div className="w-40 space-y-1.5">
                <Label htmlFor="invite_role">Role</Label>
                <Select
                  id="invite_role"
                  name="role"
                  defaultValue="reviewer"
                  disabled={current.is_demo}
                >
                  {INVITABLE.map((role) => (
                    <option key={role} value={role}>
                      {role}
                    </option>
                  ))}
                </Select>
              </div>
              <Button type="submit" disabled={inviting || current.is_demo}>
                {inviting ? "Sending…" : "Send invitation"}
              </Button>
            </form>
          </CardContent>
        </Card>
      ) : null}

      <Card aria-busy={loading}>
        <CardHeader>
          <CardTitle>Members</CardTitle>
          <CardDescription>{members.length} member(s)</CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {loading ? (
            <div className="h-20 animate-pulse rounded bg-muted" />
          ) : (
            <ul className="divide-y rounded-lg border">
              {members.map((member) => (
                <li
                  key={member.user_id}
                  className="flex flex-wrap items-center gap-3 px-3 py-3 text-sm"
                >
                  <div className="min-w-0 flex-1">
                    <p className="font-medium">{member.display_name}</p>
                    <p className="truncate text-xs text-muted-foreground">
                      {member.email}
                    </p>
                  </div>
                  {canManage && member.role !== "owner" ? (
                    <Select
                      aria-label={`Role for ${member.display_name}`}
                      value={member.role}
                      onChange={(event) =>
                        void changeRole(member.user_id, event.target.value)
                      }
                      disabled={busyUser === member.user_id}
                      className="w-36"
                    >
                      {INVITABLE.map((role) => (
                        <option key={role} value={role}>
                          {role}
                        </option>
                      ))}
                    </Select>
                  ) : (
                    <span className="rounded-full border px-2.5 py-0.5 text-xs font-medium">
                      {member.role}
                    </span>
                  )}
                  <span className="text-xs text-muted-foreground">
                    Joined {formatDate(member.joined_at)}
                  </span>
                  {canManage && member.role !== "owner" ? (
                    <Button
                      size="sm"
                      variant="destructive"
                      onClick={() => void removeMember(member)}
                      disabled={busyUser === member.user_id}
                    >
                      Remove
                    </Button>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      {canManage ? (
        <Card>
          <CardHeader>
            <CardTitle>Pending invitations</CardTitle>
            <CardDescription>
              Unaccepted invitations appear here until they expire or are
              revoked.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {invitations.length === 0 ? (
              <p className="rounded-lg border bg-muted/40 p-4 text-sm text-muted-foreground">
                No pending invitations.
              </p>
            ) : (
              <ul className="divide-y rounded-lg border">
                {invitations.map((invitation) => (
                  <li
                    key={invitation.id}
                    className="flex flex-wrap items-center gap-3 px-3 py-3 text-sm"
                  >
                    <div className="min-w-0 flex-1">
                      <p className="font-medium">{invitation.email}</p>
                      <p className="text-xs text-muted-foreground">
                        {invitation.role} · expires {formatDate(invitation.expires_at)}
                      </p>
                    </div>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => void revoke(invitation)}
                      disabled={busyUser === invitation.id}
                    >
                      Revoke
                    </Button>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
