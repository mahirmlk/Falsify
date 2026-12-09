"use client";

import * as React from "react";
import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ApiError,
  api,
  clearStoredSession,
  getStoredTenantId,
  storeTenantId,
} from "@/lib/api";
import type { Me, TenantRef } from "@/lib/types";

type Theme = "light" | "dark";

interface AuthContextValue {
  me: Me | undefined;
  meError: unknown;
  meLoading: boolean;
  tenantId: string;
  tenants: TenantRef[];
  role: string;
  userEmail: string;
  /** Persist tenant (+ optional token), drop all cached tenant-scoped data. */
  activateSession: (tenantId: string, token?: string) => void;
  switchTenant: (tenantId: string) => void;
  clearSession: () => void;
}

const AuthContext = React.createContext<AuthContextValue>({
  me: undefined,
  meError: null,
  meLoading: true,
  tenantId: "",
  tenants: [],
  role: "",
  userEmail: "",
  activateSession: () => {},
  switchTenant: () => {},
  clearSession: () => {},
});

export function useAuth() {
  return React.useContext(AuthContext);
}

interface ThemeContextValue {
  theme: Theme;
  setTheme: (t: Theme) => void;
  toggleTheme: () => void;
}

const ThemeContext = React.createContext<ThemeContextValue>({
  theme: "dark",
  setTheme: () => {},
  toggleTheme: () => {},
});

export function useTheme() {
  return React.useContext(ThemeContext);
}

const THEME_KEY = "falsify-theme";

function AuthProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useQueryClient();

  const [tenantId, setTenantId] = React.useState<string>("");

  React.useEffect(() => {
    setTenantId(getStoredTenantId());
  }, []);

  const meQuery = useQuery({
    queryKey: ["me", tenantId || "session"],
    queryFn: () => api.me(),
    retry: false,
  });

  // Persist the session tenant once known (and no stored choice exists).
  React.useEffect(() => {
    const serverTenant = meQuery.data?.tenant.id;
    if (serverTenant && !getStoredTenantId()) {
      storeTenantId(serverTenant);
      setTenantId(serverTenant);
    }
  }, [meQuery.data]);

  const activateSession = React.useCallback(
    // The session bearer token is deliberately NOT persisted to
    // localStorage: authentication rides on the HttpOnly cookie, so a
    // script-readable copy would only add XSS theft surface. The `token`
    // parameter is accepted for call-site compatibility and ignored.
    (nextTenantId: string, _token?: string) => {
      void _token;
      if (nextTenantId) storeTenantId(nextTenantId);
      setTenantId(nextTenantId);
      // Tenant switch must reset cached data; keys also include tenant id.
      queryClient.clear();
    },
    [queryClient],
  );

  const switchTenant = React.useCallback(
    (nextTenantId: string) => activateSession(nextTenantId),
    [activateSession],
  );

  const clearSession = React.useCallback(() => {
    clearStoredSession();
    setTenantId("");
    queryClient.clear();
  }, [queryClient]);

  const value: AuthContextValue = {
    me: meQuery.data,
    meError: meQuery.error,
    meLoading: meQuery.isPending,
    tenantId: tenantId || meQuery.data?.tenant.id || "",
    tenants: meQuery.data?.tenants || [],
    role: meQuery.data?.role || "",
    userEmail: meQuery.data?.user.email || "",
    activateSession,
    switchTenant,
    clearSession,
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

function ThemeProvider({ children }: { children: React.ReactNode }) {
  const [theme, setThemeState] = React.useState<Theme>("dark");

  React.useEffect(() => {
    const stored = window.localStorage.getItem(THEME_KEY);
    const initial: Theme =
      stored === "light" || stored === "dark" ? stored : "dark";
    setThemeState(initial);
    document.documentElement.classList.toggle("dark", initial === "dark");
  }, []);

  const setTheme = React.useCallback((next: Theme) => {
    setThemeState(next);
    window.localStorage.setItem(THEME_KEY, next);
    document.documentElement.classList.toggle("dark", next === "dark");
  }, []);

  const toggleTheme = React.useCallback(() => {
    setTheme(theme === "dark" ? "light" : "dark");
  }, [setTheme, theme]);

  const value = React.useMemo(
    () => ({ theme, setTheme, toggleTheme }),
    [theme, setTheme, toggleTheme],
  );

  return (
    <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
  );
}

export function Providers({ children }: { children: React.ReactNode }) {
  const queryClient = React.useMemo(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            retry: (count, error) =>
              error instanceof ApiError && error.status === 401 ? false : count < 2,
            staleTime: 10_000,
          },
        },
      }),
    [],
  );
  return (
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <AuthProvider>{children}</AuthProvider>
      </ThemeProvider>
    </QueryClientProvider>
  );
}
