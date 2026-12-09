"use client";

import { useQuery } from "@tanstack/react-query";
import { Boxes } from "lucide-react";
import { useAuth } from "@/components/providers";
import {
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
} from "@/components/shared";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { shortId } from "@/lib/format";
import type { Environment } from "@/lib/types";

function EnvironmentCard({ env }: { env: Environment }) {
  const schema = env.schema || {};
  const tables = schema.tables || {};
  const operations = schema.operations || {};
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2 text-base">
          <Boxes className="h-4 w-4" aria-hidden="true" />
          {schema.domain || env.domain}.{schema.version || env.version}
          {env.builtin ? <Badge variant="secondary">built-in</Badge> : null}
        </CardTitle>
        <CardDescription className="font-mono text-xs" title={env.digest}>
          digest {shortId(env.digest, 24)}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        <div>
          <h3 className="mb-2 text-sm font-medium">Tables</h3>
          <div className="flex flex-wrap gap-1.5">
            {Object.entries(tables).map(([table, fields]) => (
              <Badge key={table} variant="outline" title={Object.entries(fields).map(([f, t]) => `${f}: ${t}`).join(", ")}>
                {table}
              </Badge>
            ))}
          </div>
          <ul className="mt-2 space-y-1 text-xs text-slate-500 dark:text-slate-400">
            {Object.entries(tables).map(([table, fields]) => (
              <li key={table}>
                <span className="font-mono text-slate-700 dark:text-slate-300">{table}</span>:{" "}
                {Object.entries(fields).map(([f, t]) => `${f} (${t})`).join(", ")}
              </li>
            ))}
          </ul>
        </div>

        <div>
          <h3 className="mb-2 text-sm font-medium">Operations</h3>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Operation</TableHead>
                <TableHead>Effect</TableHead>
                <TableHead>Arguments</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {Object.entries(operations).map(([op, spec]) => (
                <TableRow key={op}>
                  <TableCell className="font-mono text-xs">{op}</TableCell>
                  <TableCell>
                    {spec.mutation ? (
                      <Badge variant="warning">mutation</Badge>
                    ) : (
                      <Badge variant="secondary">read</Badge>
                    )}
                  </TableCell>
                  <TableCell className="font-mono text-xs text-slate-500 dark:text-slate-400">
                    {Object.entries(spec.args || {})
                      .map(([arg, type]) => `${arg}: ${type}${spec.required?.includes(arg) ? " (required)" : ""}`)
                      .join(", ") || "—"}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>

        <div className="flex flex-wrap gap-x-6 gap-y-1 text-xs text-slate-500 dark:text-slate-400">
          <span>
            Fault actions:{" "}
            <span className="font-mono">{(schema.fault_actions || []).join(", ") || "unknown"}</span>
          </span>
          <span>
            Fault stages:{" "}
            <span className="font-mono">{(schema.fault_stages || []).join(", ") || "unknown"}</span>
          </span>
        </div>
      </CardContent>
    </Card>
  );
}

export default function EnvironmentsPage() {
  const { tenantId } = useAuth();
  const query = useQuery({
    queryKey: ["environments", tenantId],
    queryFn: () => api.listEnvironments(),
    enabled: !!tenantId,
  });

  return (
    <div className="space-y-6">
      <PageHeader
        title="Environments"
        description="Versioned simulated business domains. Each trial runs against a fresh, isolated copy of the fixture state; these tools never touch real systems."
      />
      {query.isPending ? (
        <LoadingState message="Loading environments…" />
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => query.refetch()} />
      ) : !query.data || query.data.environments.length === 0 ? (
        <EmptyState title="No environments" description="The API returned no environment versions for this workspace." />
      ) : (
        <div className="space-y-4">
          {query.data.environments.map((env) => (
            <EnvironmentCard key={env.id} env={env} />
          ))}
        </div>
      )}
    </div>
  );
}
