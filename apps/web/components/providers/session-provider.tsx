"use client";

import { useRouter } from "next/navigation";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";

import {
  ApiError,
  authApi,
  getErrorMessage,
  setUnauthorizedHandler,
} from "@/lib/api/client";
import type { User } from "@/lib/api/types";
import { loginPathFor } from "@/lib/navigation";

interface SessionContextValue {
  user: User | null;
  loading: boolean;
  error: string | null;
  refresh: () => Promise<void>;
  logout: () => Promise<void>;
  logoutAll: () => Promise<void>;
}

const SessionContext = createContext<SessionContextValue | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const userRef = useRef<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const setSessionUser = useCallback((nextUser: User | null) => {
    userRef.current = nextUser;
    setUser(nextUser);
  }, []);

  const refresh = useCallback(async () => {
    try {
      const currentUser = await authApi.me();
      setSessionUser(currentUser);
      setError(null);
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 401) {
        setSessionUser(null);
        setError(null);
      } else {
        setError(getErrorMessage(caught));
      }
    } finally {
      setLoading(false);
    }
  }, [setSessionUser]);

  useEffect(() => {
    // Initial hydration from the API is a legitimate external-system sync.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refresh();
  }, [refresh]);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      if (!userRef.current) {
        return;
      }
      setSessionUser(null);
      setError(null);
      const currentPath = `${window.location.pathname}${window.location.search}${window.location.hash}`;
      router.replace(loginPathFor(currentPath));
    });
    return () => {
      setUnauthorizedHandler(null);
    };
  }, [router, setSessionUser]);

  const logout = useCallback(async () => {
    try {
      await authApi.logout();
    } catch (caught) {
      if (!(caught instanceof ApiError) || caught.status !== 401) {
        throw caught;
      }
    }
    setSessionUser(null);
  }, [setSessionUser]);

  const logoutAll = useCallback(async () => {
    await authApi.logoutAll();
    setSessionUser(null);
  }, [setSessionUser]);

  const value = useMemo<SessionContextValue>(
    () => ({ user, loading, error, refresh, logout, logoutAll }),
    [user, loading, error, refresh, logout, logoutAll],
  );

  return (
    <SessionContext.Provider value={value}>{children}</SessionContext.Provider>
  );
}

export function useSession(): SessionContextValue {
  const context = useContext(SessionContext);
  if (!context) {
    throw new Error("useSession must be used inside SessionProvider.");
  }
  return context;
}
