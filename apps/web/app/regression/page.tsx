"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Play, ShieldCheck } from "lucide-react";
import { useAuth } from "@/components/providers";
import {
  CopyButton,
  EmptyState,
  ErrorState,
  FormError,
  LoadingState,
  PageHeader,
  UnauthorizedState,
} from "@/components/shared";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label, NativeSelect } from "@/components/ui/input";
import { api } from "@/lib/api";
import { fmtDate, shortId } from "@/lib/format";
import type { RegressionSuite } from "@/lib/types";

function SuiteRunner({
  suite,
  agentVersions,
  scenarioLabel,
}: {
  suite: RegressionSuite;
  agentVersions: { id: string; label: string }[];
  scenarioLabel: (versionId: string) => string;
}) {
  const router = useRouter();
  const [agentVersionId, setAgentVersionId] = React.useState("");
  const [seedsText, setSeedsText] = React.useState("42");
  const [error, setError] = React.useState<unknown>(null);

  const runMutation = useMutation({
    mutationFn: () => {
      const seeds = seedsText
        .split(",")
        .map((s) => Number.parseInt(s.trim(), 10))
        .filter((n) => Number.isInteger(n));
      return api.createExperiment({
        name: `regression-${suite.name}`,
        agent_version_ids: [agentVersionId],
        scenario_version_ids: suite.scenario_version_ids,
        seeds: seeds.length > 0 ? seeds : [42],
        replicates: 1,
        limits: {},
        simulator: "scripted-v1",
      });
    },
    onSuccess: (created) => router.push(`/experiments/${created.id}`),
    onError: (err) => setError(err),
  });

  return (
    <div className="space-y-3 rounded-md border border-slate-200 p-3 dark:border-slate-800">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{suite.name}</span>
        <span className="font-mono text-xs text-slate-500 dark:text-slate-400">{shortId(suite.id, 12)}</span>
        <span className="text-xs text-slate-400">{fmtDate(suite.created_at)}</span>
      </div>
      <ul className="space-y-1 text-sm">
        {suite.scenario_version_ids.map((sid) => (
          <li key={sid} className="font-mono text-xs">
            {scenarioLabel(sid)} <span className="text-slate-400">({shortId(sid, 12)})</span>
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap items-end gap-2">
        <div className="min-w-52 flex-1 space-y-1.5">
          <Label htmlFor={`suite-agent-${suite.id}`}>Agent version to test</Label>
          <NativeSelect
            id={`suite-agent-${suite.id}`}
            value={agentVersionId}
            onChange={(e) => setAgentVersionId(e.target.value)}
          >
            <option value="">Select agent version…</option>
            {agentVersions.map((v) => (
              <option key={v.id} value={v.id}>
                {v.label}
              </option>
            ))}
          </NativeSelect>
        </div>
        <div className="w-36 space-y-1.5">
          <Label htmlFor={`suite-seeds-${suite.id}`}>Seeds</Label>
          <Input
            id={`suite-seeds-${suite.id}`}
            value={seedsText}
            onChange={(e) => setSeedsText(e.target.value)}
            className="font-mono"
          />
        </div>
        <Button
          size="sm"
          disabled={!agentVersionId || runMutation.isPending}
          onClick={() => {
            setError(null);
            runMutation.mutate();
          }}
        >
          <Play className="h-4 w-4" aria-hidden="true" />
          {runMutation.isPending ? "Queueing…" : "Run suite"}
        </Button>
        <CopyButton
          text={`falsify gate <comparison-id>  # compare this run against your baseline, then gate`}
          label="Copy gate CLI"
        />
      </div>
      <FormError error={error} />
      <p className="text-xs text-slate-400">
        CI exit codes: 0 gate pass · 2 gate fail · 3 insufficient evidence · 1 client/infrastructure error.
      </p>
    </div>
  );
}

export default function RegressionPage() {
  const { tenantId, role } = useAuth();
  const queryClient = useQueryClient();
  const canEdit = role === "owner" || role === "editor";
  const [name, setName] = React.useState("");
  const [selected, setSelected] = React.useState<string[]>([]);
  const [formError, setFormError] = React.useState<unknown>(null);

  const suitesQuery = useQuery({
    queryKey: ["regressionSuites", tenantId],
    queryFn: () => api.listRegressionSuites(),
    enabled: !!tenantId,
  });
  const scenariosQuery = useQuery({
    queryKey: ["scenarios", tenantId],
    queryFn: () => api.listScenarios(),
    enabled: !!tenantId,
  });
  const agentsQuery = useQuery({
    queryKey: ["agents", tenantId],
    queryFn: () => api.listAgents(),
    enabled: !!tenantId,
  });

  const scenarioVersions = React.useMemo(
    () =>
      (scenariosQuery.data?.scenarios || []).flatMap((s) =>
        s.versions.map((v) => ({
          id: v.id,
          label: `${s.key} v${v.version_no} (${v.status})`,
          key: s.key,
        })),
      ),
    [scenariosQuery.data],
  );
  const labelById = React.useMemo(() => {
    const map = new Map<string, string>();
    for (const v of scenarioVersions) map.set(v.id, v.label);
    return map;
  }, [scenarioVersions]);
  const agentVersions = React.useMemo(
    () =>
      (agentsQuery.data?.agents || []).flatMap((a) =>
        a.versions.map((v) => ({ id: v.id, label: `${a.name} v${v.version_no}` })),
      ),
    [agentsQuery.data],
  );

  const createMutation = useMutation({
    mutationFn: () => api.createRegressionSuite(name.trim(), selected),
    onSuccess: () => {
      setFormError(null);
      setName("");
      setSelected([]);
      queryClient.invalidateQueries({ queryKey: ["regressionSuites"] });
    },
    onError: (err) => setFormError(err),
  });

  const suites = suitesQuery.data?.regression_suites || [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Regression suites"
        description="Named immutable sets of scenario versions. Clone a failing trial into a regression scenario from the trial page, add it here, and re-run the suite against a fixed agent."
      />

      {canEdit ? (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <ShieldCheck className="h-4 w-4" aria-hidden="true" /> Create suite
            </CardTitle>
            <CardDescription>Select scenario versions to pin into the suite. The set is immutable once created.</CardDescription>
          </CardHeader>
          <CardContent>
            <form
              className="space-y-3"
              onSubmit={(e) => {
                e.preventDefault();
                setFormError(null);
                createMutation.mutate();
              }}
            >
              <div className="space-y-1.5">
                <Label htmlFor="suite-name">Suite name</Label>
                <Input id="suite-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="refund-regressions" required />
              </div>
              <fieldset className="space-y-1.5">
                <legend className="text-sm font-medium">Scenario versions</legend>
                <div className="max-h-56 space-y-1 overflow-y-auto rounded-md border border-slate-200 p-2 dark:border-slate-800">
                  {scenariosQuery.isPending ? (
                    <p className="text-sm text-slate-500">Loading…</p>
                  ) : scenarioVersions.length === 0 ? (
                    <p className="text-sm text-slate-500 dark:text-slate-400">
                      No scenarios yet. Create and publish one under{" "}
                      <Link href="/scenarios" className="underline underline-offset-4">Scenarios</Link>.
                    </p>
                  ) : (
                    scenarioVersions.map((v) => (
                      <label key={v.id} className="flex items-center gap-2 text-sm">
                        <input
                          type="checkbox"
                          checked={selected.includes(v.id)}
                          onChange={() =>
                            setSelected((cur) => (cur.includes(v.id) ? cur.filter((x) => x !== v.id) : [...cur, v.id]))
                          }
                        />
                        <span className="font-mono text-xs">{v.label}</span>
                        <span className="font-mono text-xs text-slate-400">{shortId(v.id)}</span>
                      </label>
                    ))
                  )}
                </div>
              </fieldset>
              <FormError error={formError} />
              <Button type="submit" disabled={createMutation.isPending || !name.trim() || selected.length === 0}>
                {createMutation.isPending ? "Creating…" : `Create suite (${selected.length} scenario(s))`}
              </Button>
            </form>
          </CardContent>
        </Card>
      ) : (
        <UnauthorizedState message="Viewers cannot create regression suites." />
      )}

      {suitesQuery.isPending ? (
        <LoadingState message="Loading regression suites…" />
      ) : suitesQuery.isError ? (
        <ErrorState error={suitesQuery.error} onRetry={() => suitesQuery.refetch()} />
      ) : suites.length === 0 ? (
        <EmptyState title="No regression suites" description="Create one above from published scenario versions." />
      ) : (
        <div className="space-y-4">
          {suites.map((suite) => (
            <SuiteRunner
              key={suite.id}
              suite={suite}
              agentVersions={agentVersions}
              scenarioLabel={(id) => labelById.get(id) || id}
            />
          ))}
        </div>
      )}
    </div>
  );
}
