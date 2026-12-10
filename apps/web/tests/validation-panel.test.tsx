import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ValidationPanel } from "@/components/documents/validation-panel";
import { VALIDATION } from "./fixtures";

describe("ValidationPanel", () => {
  it("renders counts and finding details", () => {
    render(
      <ValidationPanel
        report={VALIDATION}
        canRevalidate
        revalidating={false}
        error={null}
        onRevalidate={vi.fn()}
      />,
    );

    expect(screen.getByText("1 errors")).toBeInTheDocument();
    expect(screen.getByText("0 warnings")).toBeInTheDocument();
    expect(
      screen.getByText("totals.arithmetic_mismatch"),
    ).toBeInTheDocument();
    expect(screen.getByText("Expected: 105.00 · Actual: 106.00")).toBeInTheDocument();
  });

  it("revalidates when permitted", async () => {
    const onRevalidate = vi.fn();
    render(
      <ValidationPanel
        report={VALIDATION}
        canRevalidate
        revalidating={false}
        error={null}
        onRevalidate={onRevalidate}
      />,
    );

    await userEvent.click(screen.getByRole("button", { name: "Revalidate" }));

    expect(onRevalidate).toHaveBeenCalled();
  });

  it("disables revalidation for read-only members", () => {
    render(
      <ValidationPanel
        report={VALIDATION}
        canRevalidate={false}
        revalidating={false}
        error={null}
        onRevalidate={vi.fn()}
      />,
    );

    expect(screen.getByRole("button", { name: "Revalidate" })).toBeDisabled();
  });

  it("shows a safe empty state", () => {
    render(
      <ValidationPanel
        report={null}
        canRevalidate
        revalidating={false}
        error={null}
        onRevalidate={vi.fn()}
      />,
    );

    expect(
      screen.getByText("Validation results are not available yet."),
    ).toBeInTheDocument();
  });
});
