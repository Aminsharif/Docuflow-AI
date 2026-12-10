import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ActivityTimeline } from "@/components/activity/activity-timeline";
import { AUDIT_ITEM, DOCUMENT } from "./fixtures";

describe("ActivityTimeline", () => {
  it("renders actor, action, resource and comment", () => {
    render(<ActivityTimeline items={[AUDIT_ITEM]} />);

    expect(screen.getByText("Approved")).toBeInTheDocument();
    expect(screen.getByText("Approver")).toBeInTheDocument();
    expect(screen.getByText("approver@example.com")).toBeInTheDocument();
    expect(screen.getByText("document.approved")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Document" })).toHaveAttribute(
      "href",
      `/documents/${DOCUMENT.id}`,
    );
    expect(screen.getByText("“Checked the source”")).toBeInTheDocument();
  });

  it("shows an empty state", () => {
    render(<ActivityTimeline items={[]} />);

    expect(
      screen.getByText("No audit events match this filter."),
    ).toBeInTheDocument();
  });
});
