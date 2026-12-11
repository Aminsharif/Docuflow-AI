import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { OrganizationSwitcher } from "@/components/layout/organization-switcher";
import type { Organization } from "@/lib/api/types";

const ORGANIZATIONS: Organization[] = [
  {
    id: "11111111-1111-1111-1111-111111111111",
    name: "Acme Supplies",
    slug: "acme-supplies",
    default_currency: "USD",
    role: "owner",
    is_demo: false,
    created_at: "2026-12-09T00:00:00Z",
  },
  {
    id: "22222222-2222-2222-2222-222222222222",
    name: "Northwind Logistics",
    slug: "northwind-logistics",
    default_currency: "EUR",
    role: "admin",
    is_demo: false,
    created_at: "2026-12-09T00:00:00Z",
  },
];

describe("OrganizationSwitcher", () => {
  it("renders the active organization and role", () => {
    render(
      <OrganizationSwitcher
        organizations={ORGANIZATIONS}
        currentId={ORGANIZATIONS[0].id}
        onSelect={vi.fn()}
      />,
    );

    expect(screen.getByLabelText("Organization")).toHaveValue(
      ORGANIZATIONS[0].id,
    );
    expect(screen.getByText("Owner")).toBeInTheDocument();
  });

  it("calls onSelect with the chosen organization", async () => {
    const onSelect = vi.fn();
    render(
      <OrganizationSwitcher
        organizations={ORGANIZATIONS}
        currentId={ORGANIZATIONS[0].id}
        onSelect={onSelect}
      />,
    );

    await userEvent.selectOptions(
      screen.getByLabelText("Organization"),
      ORGANIZATIONS[1].id,
    );

    expect(onSelect).toHaveBeenCalledWith(ORGANIZATIONS[1].id);
  });

  it("shows an empty state when there are no organizations", () => {
    render(
      <OrganizationSwitcher
        organizations={[]}
        currentId={null}
        onSelect={vi.fn()}
      />,
    );

    expect(screen.getByText("No organization yet")).toBeInTheDocument();
  });
});
