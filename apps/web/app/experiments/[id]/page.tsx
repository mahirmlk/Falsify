"use client";

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, Download, RefreshCw } from "lucide-react";
import { useAuth } from "@/components/providers";
import {
  CopyButton,
  EmptyState,
  ErrorState,
  FormError,
  JsonView,
  LoadingState,
  MetaGrid,
  PageHeader,
} from "@/components/shared";
import { StatusBadge, VerdictBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { API_BASE, api, downloadArtifact } from "@/lib/api";
import { fmtDate, latency, money, pct, shortId } from "@/lib/format";

const TERMINAL = new Set(["completed", "infra_error", "timed_out", "cancelled"]);

export default function ExperimentDetailPage() {
  const params = useParams();
  const experimentId = String(params.id || "");
  const { tenantId, role } = useAuth();
  const queryClient = useQueryClient();
  const [exportError, setExportError] = React.useState<unknown>(null);
  const [showManifest, setShowManifest] = React.useState(false);
  const canEdit = role === "owner" || role === "editor";

  const experimentQuery = useQuery({
    queryKey: ["experiment", tenantId, experimentId],
    queryFn: () => api.getExperiment(experimentId),
    enabled: !!tenantId && !!experimentId,
  });
  const trialsQuery = useQuery({
    queryKey: ["experimentTrials", tenantId, experimentId],
    queryFn: () => api.listExperimentTrials(experimentId, { limit: 100 }),
    enabled: !!tenantId && !!experimentId,
  });

  const status = experimentQuery.data?.status;
  const isTerminal = !status || TERMINAL.has(status);

  const refetchAll = React.useCallback(() => {
    queryClient.invalidateQueries({ queryKey: ["experiment", tenantId, experimentId] });
    queryClient.invalidateQueries({ queryKey: ["experimentTrials", tenantId, experimentId] });
  }, [queryClient, tenantId, experimentId]);

  // Live updates: SSE stream from the API; on any stream problem (or when
  // SSE is unavailable) fall back to polling while the experiment runs.
  React.useEffect(() => {
    if (!experimentId || isTerminal) return;
    let closed = false;
    let source: EventSource | null = null;
    try {
      source = new EventSource(`${API_BASE}/v1/experiments/${experimentId}/stream`, {
        withCredentials: true,
      });
      source.onmessage = () => {
        if (!closed) refetchAll();
      };
      source.onerror = () => {
        // Stream dropped or unauthorized: polling below takes over.
        source?.close();
        source = null;
      };
    } catch {
      source = null;
    }
    const poll = window.setInterval(() => {
      if (!closed) refetchAll();
    }, 3000);
    return () => {
      closed = true;
      source?.close();
      window.clearInterval(poll);
    };
  }, [experimentId, isTerminal, refetchAll]);

  const cancelMutation = useMutation({
    mutationFn: () => api.cancelExperiment(experimentId),
    onSuccess: refetchAll,
  });

  async function doExport(format: "json" | "junit") {
    setExportError(null);
    try {
      const created = await api.createExport(experimentId, format);
      await downloadArtifact(created.download_url, `${experimentId}.${format === "junit" ? "xml" : "json"}`);
    } catch (err) {
      setExportError(err);
    }
  }

  const exp = experimentQuery.data;
  const trials = trialsQuery.data?.trials || [];
  const summary = exp?.summary;

  return (
    <div className="space-y-6">
      <PageHeader
        title={exp ? exp.name : "Experiment"}
        description="Live counts come from the API stream and polling fallback; nothing here assumes progress the server has not reported."
        actions={
          <>
            <Button variant="outline" size="sm" onClick={refetchAll}>
              <RefreshCw className="h-4 w-4" aria-hidden="true" /> Refresh
            </Button>
            {canEdit && !isTerminal ? (
              <Button
                variant="destructive"
                size="sm"
                disabled={cancelMutation.isPending}
                onClick={() => cancelMutation.mutate()}
              >
                <Ban className="h-4 w-4" aria-hidden="true" />
                {cancelMutation.isPending ? "Cancelling…" : "Cancel"}
              </Button>
            ) : null}
            <Button variant="outline" size="sm" onClick={() => doExport("json")}>
              <Download className="h-4 w-4" aria-hidden="true" /> Export JSON
            </Button>
            <Button variant="outline" size="sm" onClick={() => doExport("junit")}>
              <Download className="h-4 w-4" aria-hidden="true" /> Export JUnit
            </Button>
          </>
        }
      />
      <FormError error={exportError} />
      {cancelMutation.isError ? <FormError error={cancelMutation.error} /> : null}

      {experimentQuery.isPending || trialsQuery.isPending ? (
        <LoadingState message="Loading experiment…" />
      ) : experimentQuery.isError ? (
        <ErrorState error={experimentQuery.error} onRetry={() => experimentQuery.refetch()} />
      ) : exp ? (
        <>
          <Card>
            <CardContent className="space-y-3 pt-4">
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge value={exp.status} />
                <span className="font-mono text-xs text-slate-500 dark:text-slate-400" title={exp.manifest_digest}>
                  manifest {shortId(exp.manifest_digest, 20)}
                </span>
                <CopyButton text={experimentId} label="Copy ID" size="sm" />
                <span className="text-sm text-slate-500 dark:text-slate-400">
                  {isTerminal ? "Terminal — no further updates expected." : "Running — updates stream in via SSE with polling fallback."}
                </span>
              </div>
              {summary ? (
                <MetaGrid
                  items={[
                    { label: "Planned", value: String(summary.planned) },
                    { label: "Strict completion", value: `${pct(summary.strict_completion)} (${summary.counts.pass}/${summary.planned})` },
                    { label: "Conditional success", value: pct(summary.conditional_success) },
                    { label: "Evidence coverage", value: pct(summary.evidence_coverage) },
                    { label: "Policy-violation trials", value: String(summary.policy_violation_trials) },
                    { label: "Recovery rate", value: `${pct(summary.recovery_rate)} (n=${summary.recovery_denominator})` },
                    { label: "Known cost", value: summary.total_cost_usd === null ? "unknown" : money(summary.total_cost_usd) },
                    { label: "Cost / verified success", value: money(summary.cost_per_verified_success) },
                    { label: "p50 latency", value: latency(summary.latency_p50_s) },
                    { label: "p95 latency", value: latency(summary.latency_p95_s) },
                    { label: "Distinct scenarios", value: String(summary.distinct_scenarios) },
                    { label: "Created", value: fmtDate(exp.created_at) },
                  ]}
                />
              ) : null}
              <div>
                <Button variant="ghost" size="sm" onClick={() => setShowManifest((v) => !v)}>
                  {showManifest ? "Hide manifest" : "Show manifest"}
                </Button>
                {showManifest ? <JsonView data={exp.manifest} className="mt-2" /> : null}
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Trials</CardTitle>
              <CardDescription>
                {trials.length} shown of {trialsQuery.data?.total ?? trials.length}. Open a trial for its
                transcript, state diff and predicate evidence.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {trialsQuery.isError ? (
                <ErrorState error={trialsQuery.error} onRetry={() => trialsQuery.refetch()} />
              ) : trials.length === 0 ? (
                <EmptyState title="No trials yet" description="Trials appear here once the experiment is admitted." />
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Trial</TableHead>
                      <TableHead>Status</TableHead>
                      <TableHead>Verdict</TableHead>
                      <TableHead>Seed / rep</TableHead>
                      <TableHead>Evidence</TableHead>
                      <TableHead>Policy</TableHead>
                      <TableHead>Cost</TableHead>
                      <TableHead>Latency</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {trials.map((t) => (
                      <TableRow key={t.id}>
                        <TableCell>
                          <Link href={`/trials/${t.id}`} className="font-mono text-xs underline-offset-4 hover:underline">
                            {shortId(t.id, 12)}
                          </Link>
                          {t.fault_injected ? (
                            <span className="ml-2 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-medium text-amber-800 dark:bg-amber-950 dark:text-amber-200">
                              fault
                            </span>
                          ) : null}
                        </TableCell>
                        <TableCell>
                          <StatusBadge value={t.status} />
                        </TableCell>
                        <TableCell>
                          <VerdictBadge verdict={t.verdict} />
                        </TableCell>
                        <TableCell className="font-mono text-xs">
                          {t.seed} / {t.replicate}
                        </TableCell>
                        <TableCell className="font-mono text-xs">
                          {t.evidence_complete ? "complete" : "incomplete"}
                        </TableCell>
                        <TableCell className="font-mono text-xs">{t.policy_violations}</TableCell>
                        <TableCell className="font-mono text-xs">{money(t.cost_usd)}</TableCell>
                        <TableCell className="font-mono text-xs">{latency(t.latency_s)}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>
        </>
      ) : null}
    </div>
  );
}
