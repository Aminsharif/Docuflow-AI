"use client";

import { Building2 } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import type { Organization } from "@/lib/api/types";

interface OrganizationSwitcherProps {
  organizations: Organization[];
  currentId: string | null;
  loading?: boolean;
  disabled?: boolean;
  onSelect: (organizationId: string) => void;
}

const ROLE_LABELS: Record<string, string> = {
  owner: "Owner",
  admin: "Admin",
  reviewer: "Reviewer",
  approver: "Approver",
  viewer: "Viewer",
};

export function OrganizationSwitcher({
  organizations,
  currentId,
  loading = false,
  disabled = false,
  onSelect,
}: OrganizationSwitcherProps) {
  const current = organizations.find(
    (organization) => organization.id === currentId,
  );

  if (loading) {
    return (
      <div
        aria-label="Loading organizations"
        aria-busy="true"
        className="h-10 w-48 animate-pulse rounded-lg bg-muted"
      />
    );
  }

  return (
    <div className="flex items-center gap-2">
      <Building2
        aria-hidden="true"
        className="hidden h-4 w-4 text-muted-foreground sm:block"
      />
      <Label htmlFor="organization-switcher" className="sr-only">
        Organization
      </Label>
      {organizations.length === 0 ? (
        <span className="text-sm text-muted-foreground">
          No organization yet
        </span>
      ) : (
        <Select
          id="organization-switcher"
          value={currentId ?? ""}
          onChange={(event) => onSelect(event.target.value)}
          disabled={disabled}
          className="w-44 sm:w-52"
        >
          <option value="" disabled>
            Select organization
          </option>
          {organizations.map((organization) => (
            <option key={organization.id} value={organization.id}>
              {organization.name}
            </option>
          ))}
        </Select>
      )}
      {current ? (
        <Badge variant="muted" className="hidden md:inline-flex">
          {ROLE_LABELS[current.role] ?? current.role}
        </Badge>
      ) : null}
    </div>
  );
}
