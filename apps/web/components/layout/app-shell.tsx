"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  ArrowRight,
  CheckSquare,
  FileText,
  LayoutDashboard,
  LogOut,
  Settings,
  Workflow,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";

import { BrandMark } from "@/components/brand";
import { OrganizationSwitcher } from "@/components/layout/organization-switcher";
import {
  OrganizationProvider,
  useOrganizations,
} from "@/components/providers/organization-provider";
import { useSession } from "@/components/providers/session-provider";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { getErrorMessage } from "@/lib/api/client";
import { loginPathFor } from "@/lib/navigation";
import { cn } from "@/lib/utils";

interface NavItem {
  label: string;
  icon: LucideIcon;
  href?: string;
  soon?: boolean;
}

const NAV_ITEMS: NavItem[] = [
  { label: "Dashboard", href: "/dashboard", icon: LayoutDashboard },
  { label: "Documents", href: "/documents", icon: FileText },
  { label: "Approvals", href: "/approvals", icon: CheckSquare },
  { label: "Automation", href: "/automation", icon: Workflow },
  { label: "Activity", href: "/activity", icon: Activity },
  { label: "Settings", href: "/settings", icon: Settings },
];

function NavLinks({
  pathname,
  mobile = false,
}: {
  pathname: string;
  mobile?: boolean;
}) {
  return (
    <nav
      aria-label="Primary"
      className={cn(mobile ? "flex gap-1 overflow-x-auto" : "space-y-1")}
    >
      {NAV_ITEMS.map((item) => {
        const Icon = item.icon;
        if (item.soon || !item.href) {
          return (
            <div
              key={item.label}
              aria-disabled="true"
              className={cn(
                "flex items-center gap-3 rounded-lg px-3 py-2 text-sm text-muted-foreground/70",
                mobile ? "shrink-0" : "",
              )}
            >
              <Icon aria-hidden="true" className="h-4 w-4" />
              <span>{item.label}</span>
              <Badge
                variant="muted"
                className="ml-auto text-[10px] tracking-wide uppercase"
              >
                Soon
              </Badge>
            </div>
          );
        }

        const active =
          pathname === item.href || pathname.startsWith(`${item.href}/`);
        return (
          <Link
            key={item.label}
            href={item.href}
            aria-current={active ? "page" : undefined}
            className={cn(
              "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
              mobile ? "shrink-0" : "",
              active
                ? "bg-secondary text-primary"
                : "text-muted-foreground hover:bg-muted hover:text-foreground",
            )}
          >
            <Icon aria-hidden="true" className="h-4 w-4" />
            <span>{item.label}</span>
          </Link>
        );
      })}
    </nav>
  );
}

function WorkspaceHeader() {
  const { user, logout } = useSession();
  const router = useRouter();
  const pathname = usePathname();
  const {
    organizations,
    current,
    loading,
    selectOrganization,
    error: organizationError,
  } = useOrganizations();
  const [switching, setSwitching] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  async function handleSelect(organizationId: string) {
    setSwitching(true);
    setActionError(null);
    try {
      await selectOrganization(organizationId);
    } catch (caught) {
      setActionError(getErrorMessage(caught));
    } finally {
      setSwitching(false);
    }
  }

  async function handleLogout() {
    setActionError(null);
    try {
      await logout();
      router.replace("/login");
    } catch (caught) {
      setActionError(getErrorMessage(caught));
    }
  }

  return (
    <header className="sticky top-0 z-20 border-b bg-white/90 backdrop-blur">
      <div className="flex h-16 items-center gap-3 px-4 sm:px-6 lg:px-8">
        <div className="flex items-center gap-2 lg:hidden">
          <BrandMark className="h-8 w-8" />
          <span className="text-sm font-semibold">DocuFlow AI</span>
        </div>

        <div className="ml-auto flex items-center gap-2 sm:gap-3">
          <OrganizationSwitcher
            organizations={organizations}
            currentId={current?.id ?? null}
            loading={loading}
            disabled={switching}
            onSelect={(organizationId) => void handleSelect(organizationId)}
          />

          {user ? (
            <div className="hidden text-right sm:block">
              <p className="text-sm leading-tight font-medium">
                {user.display_name}
              </p>
              <p className="text-xs leading-tight text-muted-foreground">
                {user.email}
              </p>
            </div>
          ) : null}

          <Button
            variant="ghost"
            size="icon"
            onClick={() => void handleLogout()}
            aria-label="Log out"
            title="Log out"
          >
            <LogOut aria-hidden="true" />
          </Button>
        </div>
      </div>

      {actionError ? (
        <div className="px-4 pb-3 sm:px-6 lg:px-8">
          <Alert variant="destructive" className="py-2">
            <AlertDescription>{actionError}</AlertDescription>
          </Alert>
        </div>
      ) : null}

      {organizationError ? (
        <div className="px-4 pb-3 sm:px-6 lg:px-8">
          <Alert variant="destructive" className="py-2">
            <AlertDescription>{organizationError}</AlertDescription>
          </Alert>
        </div>
      ) : null}

      {current?.is_demo ? (
        <div className="border-t bg-amber-50 px-4 py-2 text-xs text-amber-900 sm:px-6 lg:px-8">
          <span className="font-medium">Sandbox demo.</span> Prepared fictional
          invoices only. No real emails, payments, webhooks or uploads are
          performed.
        </div>
      ) : null}

      <div className="border-t px-2 py-2 lg:hidden">
        <NavLinks pathname={pathname} mobile />
      </div>
    </header>
  );
}

function WorkspaceLoading() {
  return (
    <div className="flex min-h-screen items-center justify-center gap-3 text-sm text-muted-foreground">
      <Spinner />
      Loading your workspace…
    </div>
  );
}

function WorkspaceError({
  message,
  onRetry,
}: {
  message: string;
  onRetry: () => void;
}) {
  return (
    <div className="flex min-h-screen items-center justify-center p-6">
      <div className="w-full max-w-md rounded-xl border bg-card p-6 shadow-sm">
        <h1 className="text-lg font-semibold">Workspace unavailable</h1>
        <p className="mt-2 text-sm text-muted-foreground">{message}</p>
        <Button className="mt-4" onClick={onRetry}>
          Try again <ArrowRight aria-hidden="true" />
        </Button>
      </div>
    </div>
  );
}

function AppShellLayout({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { current } = useOrganizations();

  return (
    <div className="min-h-screen bg-background">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-4 focus:left-4 focus:z-50 focus:rounded-lg focus:bg-primary focus:px-4 focus:py-2 focus:text-sm focus:text-primary-foreground"
      >
        Skip to content
      </a>

      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 flex-col border-r bg-white lg:flex">
        <div className="flex h-16 items-center gap-3 border-b px-5">
          <BrandMark />
          <div>
            <p className="text-sm leading-tight font-semibold">DocuFlow AI</p>
            <p className="text-xs leading-tight text-muted-foreground">
              Invoice workflow
            </p>
          </div>
        </div>
        <div className="flex-1 overflow-y-auto p-3">
          <NavLinks pathname={pathname} />
        </div>
        <div className="border-t p-4">
          <p className="text-xs font-medium text-muted-foreground">
            Review workflow
          </p>
          <p className="mt-1 text-xs text-muted-foreground">
            Upload, extraction, validation, approval and signed automation are
            available.
          </p>
        </div>
      </aside>

      <div className="lg:pl-64">
        <WorkspaceHeader />
        <main id="main-content" className="px-4 py-8 sm:px-6 lg:px-8">
          {/* Tenant-scoped page state (upload queues, forms, filters,
              pagination) must not survive an organization switch. */}
          <div key={current?.id ?? "no-organization"}>{children}</div>
        </main>
      </div>
    </div>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const { user, loading, error, refresh } = useSession();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (!loading && !user && !error) {
      const currentPath = `${pathname}${window.location.search}${window.location.hash}`;
      router.replace(loginPathFor(currentPath));
    }
  }, [loading, user, error, router, pathname]);

  if (loading) {
    return <WorkspaceLoading />;
  }

  if (error && !user) {
    return <WorkspaceError message={error} onRetry={() => void refresh()} />;
  }

  if (!user) {
    return <WorkspaceLoading />;
  }

  return (
    <OrganizationProvider>
      <AppShellLayout>{children}</AppShellLayout>
    </OrganizationProvider>
  );
}
