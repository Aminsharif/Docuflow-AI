import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { InvoiceEditor } from "@/components/documents/invoice-editor";
import { ApiError } from "@/lib/api/client";
import { INVOICE } from "./fixtures";

describe("InvoiceEditor", () => {
  it("renders extracted values", () => {
    render(
      <InvoiceEditor
        invoice={INVOICE}
        canEdit
        onSave={vi.fn().mockResolvedValue(undefined)}
        onReload={vi.fn()}
      />,
    );

    expect(screen.getByLabelText("Vendor")).toHaveValue("Demo Supplies Ltd");
    expect(screen.getByLabelText("Total")).toHaveValue("105.00");
    expect(screen.getByLabelText("Line 1 description")).toHaveValue(
      "Demo widget",
    );
  });

  it("submits corrections with the current version", async () => {
    const onSave = vi.fn().mockResolvedValue(undefined);
    render(
      <InvoiceEditor
        invoice={INVOICE}
        canEdit
        onSave={onSave}
        onReload={vi.fn()}
      />,
    );

    const total = screen.getByLabelText("Total");
    await userEvent.clear(total);
    await userEvent.type(total, "127.00");
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(onSave).toHaveBeenCalledWith(
      expect.objectContaining({
        version: 1,
        total: "127.00",
        reason: null,
        line_items: [
          expect.objectContaining({
            description: "Demo widget",
            line_total: "100.00",
          }),
        ],
      }),
    );
  });

  it("shows the conflict state and offers a reload", async () => {
    const onReload = vi.fn();
    render(
      <InvoiceEditor
        invoice={INVOICE}
        canEdit
        onSave={vi
          .fn()
          .mockRejectedValue(
            new ApiError("Version conflict.", {
              status: 409,
              code: "version_conflict",
            }),
          )}
        onReload={onReload}
      />,
    );

    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(await screen.findByText("This invoice changed")).toBeInTheDocument();
    await userEvent.click(
      screen.getByRole("button", { name: "Reload invoice" }),
    );
    expect(onReload).toHaveBeenCalled();
  });

  it("is read-only when editing is not allowed", () => {
    render(
      <InvoiceEditor
        invoice={INVOICE}
        canEdit={false}
        onSave={vi.fn()}
        onReload={vi.fn()}
      />,
    );

    expect(
      screen.getByText(/This invoice is read-only/),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save changes" })).toBeDisabled();
  });
});
