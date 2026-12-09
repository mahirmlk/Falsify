"use client";

import * as React from "react";
import {
  AlertTriangle,
  Check,
  Copy,
  Inbox,
  Loader2,
  Lock,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { ApiError } from "@/lib/api";
import { cn } from "@/lib/utils";

export function PageHeader({
  title,
  description,
  actions,
}: {
  title: string;
  description?: string;
  actions?: React.ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0">
        <h1 className="text-xl font-semibold tracking-tight text-slate-900 dark:text-slate-50">
          {title}
        </h1>
        {description ? (
          <p className="mt-1 max-w-2xl text-sm text-slate-500 dark:text-slate-400">
            {description}
          </p>
        ) : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </div>
  );
}

export function LoadingState({ message = "Loading…" }: { message?: string }) {
  return (
    <div
      role="status"
      className="flex items-center justify-center gap-2 py-14 text-sm text-slate-500 dark:text-slate-400"
    >
      <Loader2 className="h-5 w-5 animate-spin" aria-hidden="true" />
      {message}
    </div>
  );
}

export function ErrorState({
  error,
  onRetry,
  title = "Could not load this data",
}: {
  error: unknown;
  onRetry?: () => void;
  title?: string;
}) {
  const isApi = error instanceof ApiError;
  const message =
    error instanceof Error ? error.message : "An unexpected error occurred.";
  return (
    <Card className="border-red-200 dark:border-red-900">
      <CardContent className="flex flex-col items-center gap-2 py-10 text-center">
        <AlertTriangle
          className="h-8 w-8 text-red-500 dark:text-red-400"
          aria-hidden="true"
        />
        <p className="font-medium text-slate-900 dark:text-slate-100">{title}</p>
        <p className="max-w-md text-sm text-slate-500 dark:text-slate-400">
          {message}
          {isApi && error.code ? (
            <>
              {" "}
              <span className="font-mono text-xs">({error.code})</span>
            </>
          ) : null}
        </p>
        {onRetry ? (
          <Button variant="outline" size="sm" onClick={onRetry} className="mt-2">
            Retry
          </Button>
        ) : null}
      </CardContent>
    </Card>
  );
}

export function UnauthorizedState({ message }: { message?: string }) {
  return (
    <Card>
      <CardContent className="flex flex-col items-center gap-2 py-10 text-center">
        <Lock className="h-8 w-8 text-slate-400" aria-hidden="true" />
        <p className="font-medium text-slate-900 dark:text-slate-100">Unauthorized</p>
        <p className="max-w-md text-sm text-slate-500 dark:text-slate-400">
          {message || "Your role does not have permission to view this."}
        </p>
      </CardContent>
    </Card>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description?: string;
  action?: React.ReactNode;
}) {
  return (
    <Card>
      <CardContent className="flex flex-col items-center gap-2 py-10 text-center">
        <Inbox className="h-8 w-8 text-slate-400" aria-hidden="true" />
        <p className="font-medium text-slate-900 dark:text-slate-100">{title}</p>
        {description ? (
          <p className="max-w-md text-sm text-slate-500 dark:text-slate-400">
            {description}
          </p>
        ) : null}
        {action ? <div className="mt-2">{action}</div> : null}
      </CardContent>
    </Card>
  );
}

/** Inline form/mutation error banner. */
export function FormError({ error }: { error: unknown }) {
  if (!error) return null;
  const message = error instanceof Error ? error.message : String(error);
  const lines: string[] = [];
  if (error instanceof ApiError) {
    const raw = error.details?.errors;
    if (Array.isArray(raw)) {
      for (const e of raw) {
        if (typeof e === "string") lines.push(e);
        else if (e && typeof e === "object") {
          const o = e as Record<string, unknown>;
          const loc = Array.isArray(o.loc) ? o.loc.join(".") : "";
          const msg = typeof o.msg === "string" ? o.msg : JSON.stringify(o);
          lines.push(loc ? `${loc}: ${msg}` : msg);
        }
      }
    }
  }
  return (
    <div
      role="alert"
      className="rounded-md border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-800 dark:border-red-900 dark:bg-red-950/60 dark:text-red-200"
    >
      <p className="font-medium">{message}</p>
      {lines.length > 0 ? (
        <ul className="mt-1 list-disc pl-5 text-xs">
          {lines.map((line, i) => (
            <li key={i}>{line}</li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

export function JsonView({
  data,
  className,
  maxHeight = "max-h-96",
}: {
  data: unknown;
  className?: string;
  maxHeight?: string;
}) {
  const text =
    typeof data === "string" ? data : JSON.stringify(data, null, 2);
  return (
    <pre
      className={cn(
        "overflow-auto rounded-md border border-slate-200 bg-slate-50 p-3 font-mono text-xs leading-relaxed text-slate-800 dark:border-slate-800 dark:bg-slate-950 dark:text-slate-200",
        maxHeight,
        className,
      )}
    >
      {text}
    </pre>
  );
}

export function CopyButton({
  text,
  label = "Copy",
  size = "sm",
}: {
  text: string;
  label?: string;
  size?: "sm" | "default";
}) {
  const [copied, setCopied] = React.useState(false);
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  }
  return (
    <Button
      variant="outline"
      size={size}
      onClick={copy}
      aria-live="polite"
      className="gap-1.5"
    >
      {copied ? (
        <Check className="h-3.5 w-3.5 text-emerald-600" aria-hidden="true" />
      ) : (
        <Copy className="h-3.5 w-3.5" aria-hidden="true" />
      )}
      {copied ? "Copied" : label}
    </Button>
  );
}

/** Definition-list style grid for trial/experiment metadata. */
export function MetaGrid({
  items,
}: {
  items: { label: string; value: React.ReactNode }[];
}) {
  return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3 lg:grid-cols-4">
      {items.map((item) => (
        <div key={item.label} className="min-w-0">
          <dt className="text-xs font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">
            {item.label}
          </dt>
          <dd className="mt-0.5 truncate text-sm text-slate-900 dark:text-slate-100">
            {item.value}
          </dd>
        </div>
      ))}
    </dl>
  );
}
