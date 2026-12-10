import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { DocumentActions } from "@/components/documents/document-actions";
import { DOCUMENT } from "./fixtures";

function renderActions(
  overrides: Partial<React.ComponentProps<typeof DocumentActions>> = {},
) {
  const props: React.ComponentProps<typeof DocumentActions> = {
    document: DOCUMENT,
    role: "reviewer",
    busy: false,
    error: null,
    onProcess: vi.fn(),
    onRetry: vi.fn(),
    onSubmit: vi.fn(),
    onApprove: vi.fn(),
    onReject: vi.fn(),
    ...overrides,
  };
  render(<DocumentActions {...props} />);
  return props;
}

describe("DocumentActions", () => {
  it("lets a reviewer submit a reviewed document", () => {
    renderActions();

    expect(
      screen.getByRole("button", { name: "Submit for approval" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Approve" }),
    ).not.toBeInTheDocument();
  });

  it("lets an approver approve with a comment", async () => {
    const onApprove = vi.fn();
    renderActions({
      document: { ...DOCUMENT, status: "pending_approval" },
      role: "approver",
      onApprove,
    });

    await userEvent.type(
      screen.getByLabelText("Decision comment (optional)"),
      "Checked the source",
    );
    await userEvent.click(screen.getByRole("button", { name: "Approve" }));

    expect(onApprove).toHaveBeenCalledWith("Checked the source");
  });

  it("hides decisions from viewers", () => {
    renderActions({
      document: { ...DOCUMENT, status: "pending_approval" },
      role: "viewer",
    });

    expect(
      screen.getByText(
        "No review actions are available for your role in this state.",
      ),
    ).toBeInTheDocument();
  });

  it("shows processing controls for an uploaded document", async () => {
    const onProcess = vi.fn();
    renderActions({
      document: { ...DOCUMENT, status: "uploaded" },
      role: "owner",
      onProcess,
    });

    await userEvent.click(
      screen.getByRole("button", { name: "Queue processing" }),
    );
    expect(onProcess).toHaveBeenCalled();
  });
});
