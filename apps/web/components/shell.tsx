"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Beaker,
  Bot,
  Boxes,
  FileText,
  FlaskConical,
  GitCompareArrows,
  LayoutDashboard,
  Loader2,
  LogOut,
  Settings,
  ShieldCheck,
} from "lucide-react";
import { useAuth } from "@/components/providers";
import { ThemeToggle } from "@/components/theme-toggle";
import { Button } from "@/components/ui/button";
import { NativeSelect } from "@/components/ui/input";
import { api, ApiError } from "@/lib/api";
import { cn } from "@/lib/utils";

const NAV = [
  { href: "/", label: "Overview", icon: LayoutDashboard, exact: true },
  { href: "/agents", label: "Agents", icon: Bot },
  { href: "/environments", label: "Environments", icon: Boxes },
  { href: "/scenarios", label: "Scenarios", icon: FileText },
  { href: "/experiments", label: "Experiments", icon: FlaskConical },
  { href: "/compare", label: "Compare", icon: GitCompareArrows },
  { href: "/regression", label: "Regression", icon: ShieldCheck },
  { href: "/settings", label: "Settings", icon: Settings },
] as const;

function isActive(pathname: string, href: string, exact?: boolean) {
  if (exact) return pathname === href;
  return pathname === href || pathname.startsWith(`${href}/`);
}

function Brand() {
  return (
    <Link
      href="/"
      className="flex items-center gap-2 rounded-md px-2 py-1 text-slate-900 dark:text-slate-50"
      aria-label="Falsify overview"
    >
      <span className="flex h-8 w-8 items-center justify-center rounded-md bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900">
        <FlaskConical className="h-5 w-5" aria-hidden="true" />
      </span>
      <span className="text-base font-semibold tracking-tight">Falsify</span>
    </Link>
  );
}

function NavLinks({ pathname, onNavigate }: { pathname: string; onNavigate?: () => void }) {
  return (
    <nav aria-label="Primary" className="flex flex-col gap-1">
      {NAV.map((item) => {
        const active = isActive(pathname, item.href, "exact" in item ? item.exact : false);
        const Icon = item.icon;
        return (
          <Link
            key={item.href}
            href={item.href}
            onClick={onNavigate}
            aria-current={active ? "page" : undefined}
            className={cn(
              "flex items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium transition-colors",
              active
                ? "bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900"
                : "text-slate-600 hover:bg-slate-100 hover:text-slate-900 dark:text-slate-300 dark:hover:bg-slate-800 dark:hover:text-slate-50",
            )}
          >
            <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
            {item.label}
          </Link>
        );
      })}
    </nav>
  );
}

function TenantControl() {
  const { tenants, tenantId, switchTenant, me } = useAuth();

  if (tenants.length > 1) {
    return (
      <div className="px-2">
        <label
          htmlFor="tenant-select"
          className="text-xs font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400"
        >
          Workspace
        </label>
        <NativeSelect
          id="tenant-select"
          className="mt-1"
          value={tenantId}
          onChange={(e) => switchTenant(e.target.value)}
          aria-label="Select workspace"
        >
          {tenants.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name}
            </option>
          ))}
        </NativeSelect>
      </div>
    );
  }

  if (me?.tenant) {
    return (
      <div className="px-2">
        <p className="text-xs font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">
          Workspace
        </p>
        <p className="mt-1 truncate text-sm font-medium text-slate-900 dark:text-slate-100" title={me.tenant.id}>
          {me.tenant.name}
        </p>
      </div>
    );
  }
  return null;
}

function UserControl() {
  const router = useRouter();
  const { me, clearSession } = useAuth();
  const [loggingOut, setLoggingOut] = React.useState(false);

  async function logout() {
    setLoggingOut(true);
    try {
      await api.logout();
    } catch {
      // Session may already be gone; clear local state regardless.
    } finally {
      clearSession();
      setLoggingOut(false);
      router.replace("/login");
    }
  }

  return (
    <div className="flex items-center gap-2">
      <ThemeToggle />
      {me ? (
        <div className="hidden min-w-0 text-right lg:block">
          <p className="truncate text-sm font-medium text-slate-900 dark:text-slate-100" title={me.user.email}>
            {me.user.email}
          </p>
          <p className="text-xs capitalize text-slate-500 dark:text-slate-400">
            {me.role}
          </p>
        </div>
      ) : null}
      <Button
        variant="ghost"
        size="sm"
        onClick={logout}
        disabled={loggingOut}
        className="gap-1.5"
      >
        {loggingOut ? (
          <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
        ) : (
          <LogOut className="h-4 w-4" aria-hidden="true" />
        )}
        <span className="hidden sm:inline">Log out</span>
      </Button>
    </div>
  );
}

export function Shell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname() || "/";
  const router = useRouter();
  const { me, meError, meLoading } = useAuth();
  const [mobileOpen, setMobileOpen] = React.useState(false);

  const isLogin = pathname === "/login";

  // Auth guard: unauthenticated -> /login (except on /login itself).
  React.useEffect(() => {
    if (isLogin) return;
    if (meError instanceof ApiError && meError.status === 401) {
      router.replace("/login");
    }
  }, [isLogin, meError, router]);

  if (isLogin) {
    return <>{children}</>;
  }

  if (meLoading) {
    return (
      <div
        role="status"
        className="flex min-h-screen items-center justify-center gap-2 text-sm text-slate-500 dark:text-slate-400"
      >
        <Loader2 className="h-5 w-5 animate-spin" aria-hidden="true" />
        Restoring session…
      </div>
    );
  }

  if (meError instanceof ApiError && meError.status === 401) {
    return (
      <div
        role="status"
        className="flex min-h-screen items-center justify-center gap-2 text-sm text-slate-500 dark:text-slate-400"
      >
        <Loader2 className="h-5 w-5 animate-spin" aria-hidden="true" />
        Redirecting to sign in…
      </div>
    );
  }

  if (meError) {
    const message = meError instanceof Error ? meError.message : "Session check failed.";
    return (
      <div className="flex min-h-screen items-center justify-center p-4">
        <div className="max-w-md text-center">
          <p className="font-medium text-slate-900 dark:text-slate-100">
            Could not verify your session
          </p>
          <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">{message}</p>
          <div className="mt-4 flex justify-center gap-2">
            <Button
              variant="outline"
              onClick={() => window.location.reload()}
            >
              Retry
            </Button>
            <Button onClick={() => router.replace("/login")}>Go to sign in</Button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-screen">
      {/* Sidebar (desktop) */}
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 flex-col border-r border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900 md:flex">
        <div className="p-3">
          <Brand />
        </div>
        <div className="px-3 pb-2">
          <TenantControl />
        </div>
        <div className="flex-1 overflow-y-auto px-3 py-2">
          <NavLinks pathname={pathname} />
        </div>
        <div className="border-t border-slate-200 p-3 dark:border-slate-800">
          <div className="flex items-center justify-between gap-2">
            <span className="flex items-center gap-1.5 text-xs text-slate-500 dark:text-slate-400">
              <Beaker className="h-3.5 w-3.5" aria-hidden="true" />
              API-backed metrics only
            </span>
          </div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top bar */}
        <header className="sticky top-0 z-20 border-b border-slate-200 bg-white/90 backdrop-blur dark:border-slate-800 dark:bg-slate-950/90">
          <div className="flex h-14 items-center justify-between gap-3 px-4">
            <div className="flex items-center gap-2 md:hidden">
              <Brand />
            </div>
            <div className="hidden items-center gap-2 text-sm text-slate-500 dark:text-slate-400 md:flex">
              {me ? (
                <span className="truncate">
                  {me.tenant.name}
                  <span className="mx-2 text-slate-300 dark:text-slate-600">/</span>
                  <span className="capitalize">{me.role}</span>
                </span>
              ) : null}
            </div>
            <UserControl />
          </div>
          {/* Mobile nav */}
          <div className="border-t border-slate-200 px-3 py-2 dark:border-slate-800 md:hidden">
            <button
              type="button"
              className="mb-2 w-full rounded-md border border-slate-300 px-3 py-1.5 text-left text-sm dark:border-slate-700"
              aria-expanded={mobileOpen}
              onClick={() => setMobileOpen((v) => !v)}
            >
              {mobileOpen ? "Close navigation" : "Open navigation"}
            </button>
            {mobileOpen ? (
              <>
                <div className="pb-2">
                  <TenantControl />
                </div>
                <NavLinks pathname={pathname} onNavigate={() => setMobileOpen(false)} />
              </>
            ) : null}
          </div>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6">
          {children}
        </main>

        <footer className="border-t border-slate-200 px-4 py-3 text-xs text-slate-500 dark:border-slate-800 dark:text-slate-400">
          Every metric on this page comes from a Falsify API response. Unknown
          cost or latency is shown as “unknown”, never as zero.
        </footer>
      </div>
    </div>
  );
}
