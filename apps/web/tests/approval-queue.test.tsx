import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ApprovalQueue } from "@/components/approvals/approval-queue";
import { APPROVAL_ITEM } from "./fixtures";

describe("ApprovalQueue", () => {
  it("shows the invoice summary and records a decision comment", async () => {
    const onApprove = vi.fn();
    render(
      <ApprovalQueue
        items={[APPROVAL_ITEM]}
        busyDocumentId={null}
        error={null}
        onApprove={onApprove}
        onReject={vi.fn()}
      />,
    );

    expect(
      screen.getByText(
        (_, element) =>
          element?.tagName === "P" &&
          element.textContent?.includes("Demo Supplies Ltd") === true &&
          element.textContent?.includes("USD 105.00") === true,
      ),
    ).toBeInTheDocument();
    await userEvent.type(
      screen.getByLabelText("Decision comment (optional)"),
      "Looks correct",
    );
    await userEvent.click(screen.getByRole("button", { name: "Approve" }));

    expect(onApprove).toHaveBeenCalledWith(APPROVAL_ITEM, "Looks correct");
  });

  it("shows an empty state", () => {
    render(
      <ApprovalQueue
        items={[]}
        busyDocumentId={null}
        error={null}
        onApprove={vi.fn()}
        onReject={vi.fn()}
      />,
    );

    expect(
      screen.getByText("No documents match this queue and filter."),
    ).toBeInTheDocument();
  });

  it("shows decision errors", () => {
    render(
      <ApprovalQueue
        items={[APPROVAL_ITEM]}
        busyDocumentId={null}
        error="The document was changed by someone else."
        onApprove={vi.fn()}
        onReject={vi.fn()}
      />,
    );

    expect(screen.getByRole("alert")).toHaveTextContent(
      "The document was changed by someone else.",
    );
  });
});
