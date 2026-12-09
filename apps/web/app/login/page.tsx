"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { FlaskConical, Loader2 } from "lucide-react";
import { useAuth } from "@/components/providers";
import { ThemeToggle } from "@/components/theme-toggle";
import { FormError } from "@/components/shared";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import { API_BASE, api } from "@/lib/api";
import { cn } from "@/lib/utils";

type Mode = "login" | "signup";

export default function LoginPage() {
  const router = useRouter();
  const { me, activateSession } = useAuth();
  const [mode, setMode] = React.useState<Mode>("login");
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [name, setName] = React.useState("");
  const [workspace, setWorkspace] = React.useState("");
  const [error, setError] = React.useState<unknown>(null);
  const [submitting, setSubmitting] = React.useState(false);

  // Already authenticated -> go straight to the app.
  React.useEffect(() => {
    if (me) router.replace("/");
  }, [me, router]);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const session =
        mode === "login"
          ? await api.login(email.trim(), password)
          : await api.signup({
              email: email.trim(),
              password,
              name: name.trim() || undefined,
              workspace_name: workspace.trim() || undefined,
            });
      // Store token + tenant, drop stale caches, then route home.
      activateSession(session.tenant.id, session.access_token);
      router.replace("/");
    } catch (err) {
      setError(err);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="flex min-h-screen flex-col bg-slate-50 dark:bg-slate-950">
      <header className="flex items-center justify-between px-4 py-3">
        <span className="flex items-center gap-2 text-slate-900 dark:text-slate-50">
          <span className="flex h-8 w-8 items-center justify-center rounded-md bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900">
            <FlaskConical className="h-5 w-5" aria-hidden="true" />
          </span>
          <span className="text-base font-semibold tracking-tight">Falsify</span>
        </span>
        <ThemeToggle />
      </header>

      <main className="flex flex-1 items-center justify-center px-4 pb-16">
        <Card className="w-full max-w-md">
          <CardHeader>
            <CardTitle className="text-lg">
              {mode === "login" ? "Sign in" : "Create your workspace"}
            </CardTitle>
            <CardDescription>
              {mode === "login"
                ? "Sign in to your Falsify workspace."
                : "Signing up creates a workspace and seeds demo agents and scenarios."}
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div
              role="tablist"
              aria-label="Authentication mode"
              className="mb-5 grid grid-cols-2 rounded-md border border-slate-300 p-1 dark:border-slate-700"
            >
              {(["login", "signup"] as Mode[]).map((m) => (
                <button
                  key={m}
                  type="button"
                  role="tab"
                  aria-selected={mode === m}
                  onClick={() => {
                    setMode(m);
                    setError(null);
                  }}
                  className={cn(
                    "rounded px-3 py-1.5 text-sm font-medium",
                    mode === m
                      ? "bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900"
                      : "text-slate-600 hover:text-slate-900 dark:text-slate-300 dark:hover:text-slate-50",
                  )}
                >
                  {m === "login" ? "Sign in" : "Sign up"}
                </button>
              ))}
            </div>

            <form onSubmit={onSubmit} className="space-y-4" noValidate={false}>
              {mode === "signup" ? (
                <>
                  <div className="space-y-1.5">
                    <Label htmlFor="name">Your name</Label>
                    <Input
                      id="name"
                      autoComplete="name"
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      placeholder="Ada Lovelace"
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="workspace">Workspace name</Label>
                    <Input
                      id="workspace"
                      autoComplete="organization"
                      value={workspace}
                      onChange={(e) => setWorkspace(e.target.value)}
                      placeholder="My Workspace"
                    />
                  </div>
                </>
              ) : null}

              <div className="space-y-1.5">
                <Label htmlFor="email">Email</Label>
                <Input
                  id="email"
                  type="email"
                  autoComplete="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@example.com"
                />
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="password">Password</Label>
                <Input
                  id="password"
                  type="password"
                  autoComplete={mode === "login" ? "current-password" : "new-password"}
                  required
                  minLength={mode === "signup" ? 8 : undefined}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder={mode === "signup" ? "At least 8 characters" : ""}
                />
                {mode === "signup" ? (
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    Must be at least 8 characters.
                  </p>
                ) : null}
              </div>

              <FormError error={error} />

              <Button type="submit" className="w-full" disabled={submitting}>
                {submitting ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                    {mode === "login" ? "Signing in…" : "Creating workspace…"}
                  </>
                ) : mode === "login" ? (
                  "Sign in"
                ) : (
                  "Create workspace"
                )}
              </Button>
            </form>

            <p className="mt-5 break-all text-center text-xs text-slate-400 dark:text-slate-500">
              API: <span className="font-mono">{API_BASE}</span>
            </p>
          </CardContent>
        </Card>
      </main>
    </div>
  );
}
