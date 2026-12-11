import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { UploadDocuments } from "@/components/documents/upload-documents";
import { documentsApi } from "@/lib/api/client";

vi.mock("@/lib/api/client", () => ({
  documentsApi: {
    upload: vi.fn(),
  },
  getErrorMessage: (error: unknown) =>
    error instanceof Error ? error.message : "Upload failed.",
}));

const upload = vi.mocked(documentsApi.upload);

beforeEach(() => {
  upload.mockReset();
});

describe("UploadDocuments", () => {
  it("uploads a selected file and reports success", async () => {
    upload.mockResolvedValue({} as never);
    const onUploaded = vi.fn();
    const user = userEvent.setup();
    render(
      <UploadDocuments organizationId="org-1" onUploaded={onUploaded} />,
    );

    const file = new File(["invoice"], "invoice.pdf", {
      type: "application/pdf",
    });
    await user.upload(screen.getByLabelText("Invoice files"), file);
    expect(screen.getByText("invoice.pdf")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Upload 1" }));

    await waitFor(() =>
      expect(upload).toHaveBeenCalledWith("org-1", file, {
        idempotencyKey: expect.any(String),
      }),
    );
    expect(await screen.findByText("Uploaded")).toBeInTheDocument();
    expect(onUploaded).toHaveBeenCalled();
  });

  it("shows a recoverable error and allows retry", async () => {
    upload.mockRejectedValueOnce(new Error("Storage unavailable."));
    const user = userEvent.setup();
    render(<UploadDocuments organizationId="org-1" />);

    const file = new File(["invoice"], "invoice.pdf", {
      type: "application/pdf",
    });
    await user.upload(screen.getByLabelText("Invoice files"), file);
    await user.click(screen.getByRole("button", { name: "Upload 1" }));

    expect(await screen.findByText("Storage unavailable.")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Upload 1" }),
    ).toBeInTheDocument();
  });

  it("rejects unsupported file types before uploading", async () => {
    const user = userEvent.setup({ applyAccept: false });
    render(<UploadDocuments organizationId="org-1" />);

    const file = new File(["notes"], "notes.txt", { type: "text/plain" });
    await user.upload(screen.getByLabelText("Invoice files"), file);

    expect(
      screen.getByText("Only PDF, JPG, JPEG or PNG files are supported."),
    ).toBeInTheDocument();
    expect(upload).not.toHaveBeenCalled();
  });
});
