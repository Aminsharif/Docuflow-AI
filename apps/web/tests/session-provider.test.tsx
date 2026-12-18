import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  SessionProvider,
  useSession,
} from "@/components/providers/session-provider";
import type { User } from "@/lib/api/types";

const mocks = vi.hoisted(() => {
  const replace = vi.fn();
  return {
    replace,
    router: { replace },
    authMe: vi.fn(),
    logout: vi.fn(),
    logoutAll: vi.fn(),
    setUnauthorizedHandler: vi.fn(),
  };
});

vi.mock("next/navigation", () => ({
  useRouter: () => mocks.router,
}));

vi.mock("@/lib/api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/client")>();
  return {
    ...actual,
    authApi: {
      ...actual.authApi,
      me: mocks.authMe,
      logout: mocks.logout,
      logoutAll: mocks.logoutAll,
    },
    setUnauthorizedHandler: mocks.setUnauthorizedHandler,
  };
});

const USER: User = {
  id: "11111111-1111-1111-1111-111111111111",
  email: "owner@example.com",
  display_name: "Owner",
  status: "active",
  email_verified_at: null,
  created_at: "2026-12-09T00:00:00Z",
};

function SessionProbe() {
  const { user, logoutAll } = useSession();
  return (
    <div>
      <span>{user ? user.email : "signed out"}</span>
      <button type="button" onClick={() => void logoutAll()}>
        Sign out all
      </button>
    </div>
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  mocks.authMe.mockResolvedValue(USER);
  mocks.logout.mockResolvedValue(undefined);
  mocks.logoutAll.mockResolvedValue(undefined);
  window.history.replaceState({}, "", "/documents");
});

describe("SessionProvider", () => {
  it("clears the session after logout-all without calling logout again", async () => {
    render(
      <SessionProvider>
        <SessionProbe />
      </SessionProvider>,
    );
    expect(await screen.findByText(USER.email)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Sign out all" }));

    await waitFor(() => {
      expect(screen.getByText("signed out")).toBeInTheDocument();
    });
    expect(mocks.logoutAll).toHaveBeenCalledTimes(1);
    expect(mocks.logout).not.toHaveBeenCalled();
  });

  it("redirects to login when an authenticated request returns 401", async () => {
    render(
      <SessionProvider>
        <SessionProbe />
      </SessionProvider>,
    );
    expect(await screen.findByText(USER.email)).toBeInTheDocument();
    const handler = mocks.setUnauthorizedHandler.mock.calls
      .map(([candidate]) => candidate)
      .find(
        (candidate): candidate is () => void => typeof candidate === "function",
      );
    expect(handler).toBeDefined();

    await act(async () => {
      handler?.();
    });

    await waitFor(() => {
      expect(mocks.replace).toHaveBeenCalledWith("/login?next=%2Fdocuments");
      expect(screen.getByText("signed out")).toBeInTheDocument();
    });
  });
});
