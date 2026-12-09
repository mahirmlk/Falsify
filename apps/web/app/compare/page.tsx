"use client";

import * as React from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { GitCompareArrows } from "lucide-react";
import { useAuth } from "@/components/providers";
import {
  EmptyState,
  ErrorState,
  FormError,
  LoadingState,
  MetaGrid,
  PageHeader,
  UnauthorizedState,
} from "@/components/shared";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label, NativeSelect } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { fmtDate, latency, money, pct, pp, shortId, wilsonText } from "@/lib/format";
import type { Comparison } from "@/lib/types";

export default function ComparePage() {
  const { tenantId, role } = useAuth();
  const canEdit = role === "owner" || role === "editor";
  const [baselineId, setBaselineId] = React.useState("");
  const [candidateId, setCandidateId] = React.useState("");
  const [formError, setFormError] = React.useState<unknown>(null);
  const [comparison, setComparison] = React.useState<Comparison | null>(null);
  const [loadedId, setLoadedId] = React.useState("");
  const [minScenarios, setMinScenarios] = React.useState("");
  const [minCoverage, setMinCoverage] = React.useState("");

  const experimentsQuery = useQuery({
    queryKey: ["experiments", tenantId],
    queryFn: () => api.listExperiments(),
    enabled: !!tenantId,
  });

  const loadedQuery = useQuery({
    queryKey: ["comparison", tenantId, loadedId],
    queryFn: () => api.getComparison(loadedId),
    enabled: !!tenantId && !!loadedId,
  });

  const createMutation = useMutation({
    mutationFn: () => {
      const gate: Record<string, unknown> = {};
      if (minScenarios.trim()) gate.min_paired_scenarios = Number.parseInt(minScenarios, 10);
      if (minCoverage.trim()) gate.min_evidence_coverage = Number.parseFloat(minCoverage);
      return api.createComparison(baselineId, candidateId, gate);
    },
    onSuccess: (created) => {
      setFormError(null);
      setComparison(created);
    },
    onError: (err) => setFormError(err),
  });

  const shown = comparison || (loadedQuery.data && loadedQuery.data.id === loadedId ? loadedQuery.data : null);
  const result = shown?.result;
  const gate = shown?.gate;
  const experiments = experimentsQuery.data?.experiments || [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Compare experiments"
        description="Matched pairing by scenario version, seed and replicate. The gate is computed server-side from stored evidence; exit codes follow the CLI contract (0 pass, 2 fail, 3 insufficient evidence)."
      />

      {experimentsQuery.isPending ? (
        <LoadingState message="Loading experiments…" />
      ) : experimentsQuery.isError ? (
        <ErrorState error={experimentsQuery.error} onRetry={() => experimentsQuery.refetch()} />
      ) : experiments.length < 2 ? (
        <EmptyState title="Need two experiments" description="Launch at least two experiments (for example baseline and candidate agents) to compare them." />
      ) : (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <GitCompareArrows className="h-4 w-4" aria-hidden="true" /> Baseline vs candidate
            </CardTitle>
            <CardDescription>Both experiments should use the same scenario versions, seeds and trial counts.</CardDescription>
          </CardHeader>
          <CardContent>
            <form
              className="space-y-4"
              onSubmit={(e) => {
                e.preventDefault();
                setFormError(null);
                setComparison(null);
                createMutation.mutate();
              }}
            >
              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label htmlFor="baseline">Baseline experiment</Label>
                  <NativeSelect id="baseline" value={baselineId} onChange={(e) => setBaselineId(e.target.value)} required>
                    <option value="">Select baseline…</option>
                    {experiments.map((x) => (
                      <option key={x.id} value={x.id}>
                        {x.name} ({fmtDate(x.created_at)})
                      </option>
                    ))}
                  </NativeSelect>
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="candidate">Candidate experiment</Label>
                  <NativeSelect id="candidate" value={candidateId} onChange={(e) => setCandidateId(e.target.value)} required>
                    <option value="">Select candidate…</option>
                    {experiments.map((x) => (
                      <option key={x.id} value={x.id}>
                        {x.name} ({fmtDate(x.created_at)})
                      </option>
                    ))}
                  </NativeSelect>
                </div>
              </div>
              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label htmlFor="min-scenarios">Gate: min paired scenarios (optional override)</Label>
                  <Input id="min-scenarios" type="number" min={0} value={minScenarios} onChange={(e) => setMinScenarios(e.target.value)} placeholder="server default applies" />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="min-coverage">Gate: min evidence coverage 0–1 (optional override)</Label>
                  <Input id="min-coverage" type="number" min={0} max={1} step="0.01" value={minCoverage} onChange={(e) => setMinCoverage(e.target.value)} placeholder="server default applies" />
                </div>
              </div>
              <FormError error={formError} />
              {canEdit ? (
                <Button type="submit" disabled={createMutation.isPending || !baselineId || !candidateId}>
                  {createMutation.isPending ? "Comparing…" : "Create comparison and evaluate gate"}
                </Button>
              ) : (
                <UnauthorizedState message="Viewers cannot create comparisons." />
              )}
            </form>

            <div className="mt-4 flex flex-wrap items-center gap-2">
              <Label htmlFor="load-comparison">Load comparison by ID</Label>
              <Input
                id="load-comparison"
                value={loadedId}
                onChange={(e) => setLoadedId(e.target.value.trim())}
                placeholder="comparison UUID from API or CLI"
                className="max-w-md font-mono text-xs"
              />
            </div>
          </CardContent>
        </Card>
      )}

      {loadedQuery.isError ? <ErrorState error={loadedQuery.error} onRetry={() => loadedQuery.refetch()} /> : null}

      {shown && result ? (
        <>
          <Card>
            <CardHeader>
              <CardTitle className="flex flex-wrap items-center gap-2 text-base">
                Gate verdict
                {gate ? <StatusBadge value={gate.verdict} /> : null}
                {gate ? <span className="font-mono text-xs text-slate-500">exit code {gate.exit_code}</span> : null}
              </CardTitle>
              <CardDescription>
                Comparison {shortId(shown.id, 12)} · baseline {shortId(shown.baseline_experiment_id, 12)} vs candidate{" "}
                {shortId(shown.candidate_experiment_id, 12)}
                {shown.created_at ? ` · created ${fmtDate(shown.created_at)}` : ""}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <MetaGrid
                items={[
                  { label: "Paired trials", value: String(result.paired_trials) },
                  { label: "Distinct paired scenarios", value: String(result.distinct_paired_scenarios) },
                  { label: "Unpaired baseline/candidate", value: `${result.unpaired_baseline} / ${result.unpaired_candidate}` },
                  { label: "Paired strict completion (base → cand)", value: `${pct(result.paired_baseline_strict_completion)} → ${pct(result.paired_candidate_strict_completion)}` },
                  { label: "Paired difference", value: pp(result.paired_difference) },
                  {
                    label: "Scenario-cluster bootstrap 95% CI",
                    value: result.paired_difference_bootstrap_ci
                      ? `${pp(result.paired_difference_bootstrap_ci.low)} to ${pp(result.paired_difference_bootstrap_ci.high)} (${result.paired_difference_bootstrap_ci.resamples} resamples, seed ${result.paired_difference_bootstrap_ci.seed})`
                      : "unknown",
                  },
                  { label: "Baseline Wilson 95%", value: wilsonText(result.baseline_wilson) },
                  { label: "Candidate Wilson 95%", value: wilsonText(result.candidate_wilson) },
                  { label: "Candidate cost", value: money(result.candidate.total_cost_usd) },
                  { label: "Candidate p95 latency", value: latency(result.candidate.latency_p95_s) },
                ]}
              />
              <p className="text-sm text-slate-500 dark:text-slate-400">{result.confounded_note}</p>
              {gate && gate.reasons.length > 0 ? (
                <div>
                  <h3 className="text-sm font-medium">Gate reasons</h3>
                  <ul className="mt-1 list-disc pl-5 text-sm text-slate-700 dark:text-slate-200">
                    {gate.reasons.map((r) => (
                      <li key={r}>{r}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
              {gate && gate.warnings.length > 0 ? (
                <div>
                  <h3 className="text-sm font-medium">Gate warnings</h3>
                  <ul className="mt-1 list-disc pl-5 text-sm text-slate-500 dark:text-slate-400">
                    {gate.warnings.map((r) => (
                      <li key={r}>{r}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Paired outcome matrix</CardTitle>
              <CardDescription>
                One row per matched (scenario version, seed, replicate). Diff is candidate minus baseline pass.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {result.matrix.length === 0 ? (
                <p className="py-4 text-sm text-slate-500 dark:text-slate-400">No paired trials — the experiments share no (scenario, seed, replicate) keys.</p>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Scenario version</TableHead>
                      <TableHead>Seed / rep</TableHead>
                      <TableHead>Baseline</TableHead>
                      <TableHead>Candidate</TableHead>
                      <TableHead>Diff</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {result.matrix.map((row) => (
                      <TableRow key={`${row.scenario_version_id}-${row.seed}-${row.replicate}`}>
                        <TableCell className="font-mono text-xs">{shortId(row.scenario_version_id, 12)}</TableCell>
                        <TableCell className="font-mono text-xs">{row.seed} / {row.replicate}</TableCell>
                        <TableCell>
                          <StatusBadge value={row.baseline_status} label={`${row.baseline_status}/${row.baseline_verdict || "none"}`} />
                        </TableCell>
                        <TableCell>
                          <StatusBadge value={row.candidate_status} label={`${row.candidate_status}/${row.candidate_verdict || "none"}`} />
                        </TableCell>
                        <TableCell className="font-mono">{row.paired_diff > 0 ? `+${row.paired_diff}` : row.paired_diff}</TableCell>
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
