"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FlaskConical, Play } from "lucide-react";
import { useAuth } from "@/components/providers";
import {
  EmptyState,
  ErrorState,
  FormError,
  LoadingState,
  PageHeader,
  UnauthorizedState,
} from "@/components/shared";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label, NativeSelect } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { fmtDate, pct, shortId } from "@/lib/format";

function CheckList({
  label,
  children,
  emptyText,
}: {
  label: string;
  children: React.ReactNode;
  emptyText: string;
}) {
  return (
    <fieldset className="space-y-1.5">
      <legend className="text-sm font-medium text-slate-700 dark:text-slate-200">{label}</legend>
      <div className="max-h-56 space-y-1 overflow-y-auto rounded-md border border-slate-200 p-2 dark:border-slate-800">
        {children ?? <p className="text-sm text-slate-500 dark:text-slate-400">{emptyText}</p>}
      </div>
    </fieldset>
  );
}

export default function ExperimentsPage() {
  const { tenantId, role } = useAuth();
  const router = useRouter();
  const queryClient = useQueryClient();
  const canEdit = role === "owner" || role === "editor";

  const [name, setName] = React.useState("");
  const [agentVersionIds, setAgentVersionIds] = React.useState<string[]>([]);
  const [scenarioVersionIds, setScenarioVersionIds] = React.useState<string[]>([]);
  const [seedsText, setSeedsText] = React.useState("42");
  const [replicates, setReplicates] = React.useState(1);
  const [maxConcurrency, setMaxConcurrency] = React.useState(4);
  const [maxTrialSeconds, setMaxTrialSeconds] = React.useState(120);
  const [maxToolCalls, setMaxToolCalls] = React.useState(20);
  const [maxTurns, setMaxTurns] = React.useState(12);
  const [maxCost, setMaxCost] = React.useState("");
  const [formError, setFormError] = React.useState<unknown>(null);

  const agentsQuery = useQuery({
    queryKey: ["agents", tenantId],
    queryFn: () => api.listAgents(),
    enabled: !!tenantId,
  });
  const scenariosQuery = useQuery({
    queryKey: ["scenarios", tenantId],
    queryFn: () => api.listScenarios(),
    enabled: !!tenantId,
  });
  const experimentsQuery = useQuery({
    queryKey: ["experiments", tenantId],
    queryFn: () => api.listExperiments(),
    enabled: !!tenantId,
  });

  const agentVersions = React.useMemo(
    () =>
      (agentsQuery.data?.agents || []).flatMap((a) =>
        a.versions.map((v) => ({ id: v.id, label: `${a.name} v${v.version_no}` })),
      ),
    [agentsQuery.data],
  );
  const scenarioVersions = React.useMemo(
    () =>
      (scenariosQuery.data?.scenarios || []).flatMap((s) =>
        s.versions
          .filter((v) => v.status === "published")
          .map((v) => ({ id: v.id, label: `${s.key} v${v.version_no}` })),
      ),
    [scenariosQuery.data],
  );

  const seeds = React.useMemo(() => {
    const parsed = seedsText
      .split(",")
      .map((s) => Number.parseInt(s.trim(), 10))
      .filter((n) => Number.isInteger(n));
    return parsed.length > 0 ? parsed : [42];
  }, [seedsText]);

  const planned =
    agentVersionIds.length * scenarioVersionIds.length * seeds.length * Math.max(1, replicates);

  function toggle(list: string[], setList: (v: string[]) => void, id: string) {
    setList(list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);
  }

  const launchMutation = useMutation({
    mutationFn: () => {
      const limits: Record<string, unknown> = {
        max_concurrency: maxConcurrency,
        max_trial_seconds: maxTrialSeconds,
        max_tool_calls: maxToolCalls,
        max_turns: maxTurns,
      };
      if (maxCost.trim()) limits.max_provider_cost_usd = maxCost.trim();
      return api.createExperiment({
        name: name.trim(),
        agent_version_ids: agentVersionIds,
        scenario_version_ids: scenarioVersionIds,
        seeds,
        replicates: Math.max(1, replicates),
        limits,
        simulator: "scripted-v1",
      });
    },
    onSuccess: (created) => {
      setFormError(null);
      queryClient.invalidateQueries({ queryKey: ["experiments"] });
      router.push(`/experiments/${created.id}`);
    },
    onError: (err) => setFormError(err),
  });

  return (
    <div className="space-y-6">
      <PageHeader
        title="Experiments"
        description="A matched run of agent versions × scenario versions × seeds × replicates. Every trial starts from a fresh fixture snapshot and is verified independently."
      />

      {canEdit ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Launch experiment</CardTitle>
            <CardDescription>
              Planned trials = {agentVersionIds.length} agent version(s) × {scenarioVersionIds.length} scenario
              version(s) × {seeds.length} seed(s) × {Math.max(1, replicates)} replicate(s) ={" "}
              <strong>{planned}</strong>. The API enforces tenant quotas and budget rules at admission.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form
              className="space-y-4"
              onSubmit={(e) => {
                e.preventDefault();
                setFormError(null);
                launchMutation.mutate();
              }}
            >
              <div className="space-y-1.5">
                <Label htmlFor="exp-name">Experiment name</Label>
                <Input
                  id="exp-name"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="refund-regression"
                  required
                />
              </div>

              <div className="grid gap-4 lg:grid-cols-2">
                <CheckList label="Agent versions" emptyText="No agent versions. Register one under Agents.">
                  {agentsQuery.isPending ? (
                    <p className="text-sm text-slate-500">Loading…</p>
                  ) : (
                    agentVersions.map((v) => (
                      <label key={v.id} className="flex items-center gap-2 text-sm">
                        <input
                          type="checkbox"
                          checked={agentVersionIds.includes(v.id)}
                          onChange={() => toggle(agentVersionIds, setAgentVersionIds, v.id)}
                        />
                        <span>{v.label}</span>
                        <span className="font-mono text-xs text-slate-400">{shortId(v.id)}</span>
                      </label>
                    ))
                  )}
                </CheckList>
                <CheckList label="Published scenario versions" emptyText="No published scenarios. Publish one under Scenarios.">
                  {scenariosQuery.isPending ? (
                    <p className="text-sm text-slate-500">Loading…</p>
                  ) : (
                    scenarioVersions.map((v) => (
                      <label key={v.id} className="flex items-center gap-2 text-sm">
                        <input
                          type="checkbox"
                          checked={scenarioVersionIds.includes(v.id)}
                          onChange={() => toggle(scenarioVersionIds, setScenarioVersionIds, v.id)}
                        />
                        <span className="font-mono text-xs">{v.label}</span>
                        <span className="font-mono text-xs text-slate-400">{shortId(v.id)}</span>
                      </label>
                    ))
                  )}
                </CheckList>
              </div>

              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <div className="space-y-1.5">
                  <Label htmlFor="seeds">Seeds (comma-separated)</Label>
                  <Input id="seeds" value={seedsText} onChange={(e) => setSeedsText(e.target.value)} placeholder="42, 43" className="font-mono" />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="replicates">Replicates per combination</Label>
                  <Input
                    id="replicates"
                    type="number"
                    min={1}
                    max={10}
                    value={replicates}
                    onChange={(e) => setReplicates(Number.parseInt(e.target.value || "1", 10))}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="simulator">User simulator</Label>
                  <NativeSelect id="simulator" defaultValue="scripted-v1" disabled>
                    <option value="scripted-v1">scripted-v1</option>
                  </NativeSelect>
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="max-cost">Max provider cost USD (optional)</Label>
                  <Input
                    id="max-cost"
                    value={maxCost}
                    onChange={(e) => setMaxCost(e.target.value)}
                    placeholder="Strict budgets need metered agents"
                    className="font-mono text-xs"
                  />
                </div>
              </div>

              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <div className="space-y-1.5">
                  <Label htmlFor="max-concurrency">Max concurrency</Label>
                  <Input id="max-concurrency" type="number" min={1} value={maxConcurrency} onChange={(e) => setMaxConcurrency(Number.parseInt(e.target.value || "1", 10))} />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="max-seconds">Max seconds per trial</Label>
                  <Input id="max-seconds" type="number" min={1} value={maxTrialSeconds} onChange={(e) => setMaxTrialSeconds(Number.parseInt(e.target.value || "1", 10))} />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="max-tools">Max tool calls</Label>
                  <Input id="max-tools" type="number" min={1} value={maxToolCalls} onChange={(e) => setMaxToolCalls(Number.parseInt(e.target.value || "1", 10))} />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="max-turns">Max turns</Label>
                  <Input id="max-turns" type="number" min={1} value={maxTurns} onChange={(e) => setMaxTurns(Number.parseInt(e.target.value || "1", 10))} />
                </div>
              </div>

              <FormError error={formError} />
              <Button
                type="submit"
                disabled={
                  launchMutation.isPending ||
                  !name.trim() ||
                  agentVersionIds.length === 0 ||
                  scenarioVersionIds.length === 0
                }
              >
                <Play className="h-4 w-4" aria-hidden="true" />
                {launchMutation.isPending ? "Enqueueing…" : `Launch ${planned} trial(s)`}
              </Button>
            </form>
          </CardContent>
        </Card>
      ) : (
        <UnauthorizedState message="Viewers can inspect experiments but cannot launch new ones." />
      )}

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <FlaskConical className="h-4 w-4" aria-hidden="true" /> Experiments in this workspace
          </CardTitle>
        </CardHeader>
        <CardContent>
          {experimentsQuery.isPending ? (
            <LoadingState message="Loading experiments…" />
          ) : experimentsQuery.isError ? (
            <ErrorState error={experimentsQuery.error} onRetry={() => experimentsQuery.refetch()} />
          ) : !experimentsQuery.data || experimentsQuery.data.experiments.length === 0 ? (
            <EmptyState title="No experiments yet" description="Launch one above. Counts appear only after the API returns real trials." />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Experiment</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Strict completion</TableHead>
                  <TableHead>Pass / planned</TableHead>
                  <TableHead>Evidence</TableHead>
                  <TableHead>Created</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {experimentsQuery.data.experiments.map((exp) => (
                  <TableRow key={exp.id}>
                    <TableCell>
                      <Link href={`/experiments/${exp.id}`} className="font-medium underline-offset-4 hover:underline">
                        {exp.name}
                      </Link>
                      <span className="ml-2 font-mono text-xs text-slate-400">{shortId(exp.manifest_digest, 12)}</span>
                    </TableCell>
                    <TableCell>
                      <StatusBadge value={exp.status} />
                    </TableCell>
                    <TableCell className="font-mono">{pct(exp.summary.strict_completion)}</TableCell>
                    <TableCell className="font-mono">
                      {exp.summary.counts.pass}/{exp.summary.planned}
                    </TableCell>
                    <TableCell className="font-mono">{pct(exp.summary.evidence_coverage)}</TableCell>
                    <TableCell className="text-slate-500 dark:text-slate-400">{fmtDate(exp.created_at)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
