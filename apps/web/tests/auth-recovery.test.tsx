import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ForgotPasswordForm } from "@/components/auth/forgot-password-form";
import { ResetPasswordForm } from "@/components/auth/reset-password-form";
import { VerifyEmail } from "@/components/auth/verify-email";
import { authApi } from "@/lib/api/client";

vi.mock("@/lib/api/client", () => ({
  authApi: {
    forgotPassword: vi.fn(),
    resetPassword: vi.fn(),
    verifyEmail: vi.fn(),
  },
  getErrorMessage: (error: unknown) =>
    error instanceof Error ? error.message : "Request failed.",
}));

const forgotPassword = vi.mocked(authApi.forgotPassword);
const resetPassword = vi.mocked(authApi.resetPassword);
const verifyEmail = vi.mocked(authApi.verifyEmail);

beforeEach(() => {
  forgotPassword.mockReset();
  resetPassword.mockReset();
  verifyEmail.mockReset();
});

describe("account recovery", () => {
  it("shows the generic forgot-password response", async () => {
    forgotPassword.mockResolvedValue({
      message: "If an account exists for that email, a reset link was sent.",
    });
    const user = userEvent.setup();
    render(<ForgotPasswordForm />);

    await user.type(screen.getByLabelText("Email"), "owner@example.com");
    await user.click(screen.getByRole("button", { name: "Send reset link" }));

    expect(
      await screen.findByText(
        "If an account exists for that email, a reset link was sent.",
      ),
    ).toBeInTheDocument();
    expect(forgotPassword).toHaveBeenCalledWith("owner@example.com");
  });

  it("rejects mismatched reset passwords before calling the API", async () => {
    const user = userEvent.setup();
    render(<ResetPasswordForm token="token-1234567890" />);

    await user.type(screen.getByLabelText("New password"), "correct-horse-1");
    await user.type(
      screen.getByLabelText("Confirm new password"),
      "correct-horse-2",
    );
    await user.click(screen.getByRole("button", { name: "Update password" }));

    expect(
      screen.getByText("The two passwords do not match."),
    ).toBeInTheDocument();
    expect(resetPassword).not.toHaveBeenCalled();
  });

  it("resets the password with the token", async () => {
    resetPassword.mockResolvedValue();
    const user = userEvent.setup();
    render(<ResetPasswordForm token="token-1234567890" />);

    await user.type(screen.getByLabelText("New password"), "correct-horse-1");
    await user.type(
      screen.getByLabelText("Confirm new password"),
      "correct-horse-1",
    );
    await user.click(screen.getByRole("button", { name: "Update password" }));

    await waitFor(() =>
      expect(resetPassword).toHaveBeenCalledWith(
        "token-1234567890",
        "correct-horse-1",
      ),
    );
    expect(await screen.findByText(/Your password was updated/)).toBeInTheDocument();
  });

  it("verifies an email token on load", async () => {
    verifyEmail.mockResolvedValue({} as never);
    render(<VerifyEmail token="token-1234567890" />);

    expect(
      await screen.findByText(/Your email address is verified/),
    ).toBeInTheDocument();
    expect(verifyEmail).toHaveBeenCalledWith("token-1234567890");
  });
});
