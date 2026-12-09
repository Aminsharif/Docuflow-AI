"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import { ApiError, getErrorMessage, organizationsApi } from "@/lib/api/client";
import type { Organization } from "@/lib/api/types";

interface OrganizationContextValue {
  organizations: Organization[];
  current: Organization | null;
  loading: boolean;
  error: string | null;
  refresh: () => Promise<void>;
  selectOrganization: (organizationId: string) => Promise<void>;
  createOrganization: (name: string) => Promise<Organization>;
}

const OrganizationContext = createContext<OrganizationContextValue | null>(
  null,
);

export function OrganizationProvider({ children }: { children: ReactNode }) {
  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [current, setCurrent] = useState<Organization | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const listing = await organizationsApi.list();
      setOrganizations(listing.items);

      let active: Organization | null = null;
      try {
        active = await organizationsApi.current();
      } catch (caught) {
        if (!(caught instanceof ApiError) || caught.status !== 404) {
          throw caught;
        }
      }

      if (!active && listing.items.length > 0) {
        active = await organizationsApi.switch(listing.items[0].id);
      }

      setCurrent(active);
      setError(null);
    } catch (caught) {
      setError(getErrorMessage(caught));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    // Initial hydration from the API is a legitimate external-system sync.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refresh();
  }, [refresh]);

  const selectOrganization = useCallback(async (organizationId: string) => {
    const selected = await organizationsApi.switch(organizationId);
    setCurrent(selected);
  }, []);

  const createOrganization = useCallback(
    async (name: string) => {
      const created = await organizationsApi.create({ name });
      await refresh();
      setCurrent(created);
      return created;
    },
    [refresh],
  );

  const value = useMemo<OrganizationContextValue>(
    () => ({
      organizations,
      current,
      loading,
      error,
      refresh,
      selectOrganization,
      createOrganization,
    }),
    [
      organizations,
      current,
      loading,
      error,
      refresh,
      selectOrganization,
      createOrganization,
    ],
  );

  return (
    <OrganizationContext.Provider value={value}>
      {children}
    </OrganizationContext.Provider>
  );
}

export function useOrganizations(): OrganizationContextValue {
  const context = useContext(OrganizationContext);
  if (!context) {
    throw new Error(
      "useOrganizations must be used inside OrganizationProvider.",
    );
  }
  return context;
}
