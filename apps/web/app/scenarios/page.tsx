"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { load } from "js-yaml";
import { FileText, Lock, Send } from "lucide-react";
import { useAuth } from "@/components/providers";
import {
  CopyButton,
  EmptyState,
  ErrorState,
  FormError,
  JsonView,
  LoadingState,
  PageHeader,
  UnauthorizedState,
} from "@/components/shared";
import { StatusBadge } from "@/components/status-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label, Textarea } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api } from "@/lib/api";
import { fmtDate, shortId } from "@/lib/format";
import type { ScenarioVersion } from "@/lib/types";

function ScenarioVersionCard({ version }: { version: ScenarioVersion }) {
  const visible = (version.visible || {}) as Record<string, unknown>;
  const hasHidden = Boolean(version.hidden);
  return (
    <div className="rounded-md border border-slate-200 p-3 dark:border-slate-800">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="font-medium">v{version.version_no}</span>
        <StatusBadge value={version.status} />
        <Badge variant="secondary">{version.environment}</Badge>
        <Badge variant="outline">{version.family}</Badge>
        <Badge variant="outline">{version.split}</Badge>
        <span className="font-mono text-xs text-slate-500 dark:text-slate-400" title={version.digest}>
          {shortId(version.digest, 16)}
        </span>
        <span className="text-xs text-slate-400">{fmtDate(version.created_at)}</span>
      </div>
      <p className="mt-2 text-sm text-slate-700 dark:text-slate-200">
        {String(visible.objective || "No objective in visible spec.")}
      </p>
      <Tabs defaultValue="visible" className="mt-3">
        <TabsList>
          <TabsTrigger value="visible">Visible to agent</TabsTrigger>
          <TabsTrigger value="hidden" disabled={!hasHidden}>
            Hidden verifier spec
          </TabsTrigger>
          <TabsTrigger value="spec" disabled={!version.spec}>
            Full spec
          </TabsTrigger>
        </TabsList>
        <TabsContent value="visible">
          <JsonView data={version.visible} maxHeight="max-h-72" />
        </TabsContent>
        <TabsContent value="hidden">
          {hasHidden ? (
            <JsonView data={version.hidden} maxHeight="max-h-72" />
          ) : (
            <p className="flex items-center gap-2 py-3 text-sm text-slate-500 dark:text-slate-400">
              <Lock className="h-4 w-4" aria-hidden="true" />
              Hidden checks are not shown to your role. Editors and owners can see them; agents never receive them.
            </p>
          )}
        </TabsContent>
        <TabsContent value="spec">
          {version.spec ? <JsonView data={version.spec} maxHeight="max-h-72" /> : null}
        </TabsContent>
      </Tabs>
    </div>
  );
}

export default function ScenariosPage() {
  const { tenantId, role } = useAuth();
  const queryClient = useQueryClient();
  const [yamlText, setYamlText] = React.useState("");
  const [parseError, setParseError] = React.useState<string | null>(null);
  const [createdId, setCreatedId] = React.useState<string | null>(null);
  const canEdit = role === "owner" || role === "editor";

  const scenariosQuery = useQuery({
    queryKey: ["scenarios", tenantId],
    queryFn: () => api.listScenarios(),
    enabled: !!tenantId,
  });

  const createMutation = useMutation({
    mutationFn: async (spec: unknown) => api.createScenario(spec),
    onSuccess: (created) => {
      setCreatedId(created.scenario_id);
      queryClient.invalidateQueries({ queryKey: ["scenarios"] });
    },
  });

  const publishMutation = useMutation({
    mutationFn: (scenarioId: string) => api.publishScenario(scenarioId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["scenarios"] });
    },
  });

  function onCreate(e: React.FormEvent) {
    e.preventDefault();
    setParseError(null);
    setCreatedId(null);
    let parsed: unknown;
    try {
      parsed = load(yamlText);
    } catch (err) {
      setParseError(err instanceof Error ? err.message : "YAML parse failed.");
      return;
    }
    if (!parsed || typeof parsed !== "object") {
      setParseError("YAML document must be a mapping (the scenario DSL).");
      return;
    }
    createMutation.mutate(parsed);
  }

  const draftScenarioId = createdId;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Scenarios"
        description="Typed declarative scenarios. Visible input is what the agent receives; hidden fixture, faults and checks stay server-side. Publishing freezes an immutable version."
      />

      {canEdit ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Create draft from YAML</CardTitle>
            <CardDescription>
              Paste a scenario document in the DSL shape of{" "}
              <span className="font-mono">examples/refund-scenario.yaml</span>. The server validates
              every reference before accepting it; rejected documents create nothing.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={onCreate} className="space-y-3">
              <div className="space-y-1.5">
                <Label htmlFor="scenario-yaml">Scenario YAML</Label>
                <Textarea
                  id="scenario-yaml"
                  value={yamlText}
                  onChange={(e) => setYamlText(e.target.value)}
                  rows={12}
                  className="font-mono text-xs"
                  placeholder={"schema_version: 1\nid: commerce.my-case\nversion: 1\nenvironment: commerce.v1\n…"}
                  required
                />
              </div>
              {parseError ? (
                <div role="alert" className="rounded-md border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-800 dark:border-red-900 dark:bg-red-950/60 dark:text-red-200">
                  {parseError}
                </div>
              ) : null}
              <FormError error={createMutation.error} />
              <div className="flex flex-wrap items-center gap-2">
                <Button type="submit" disabled={createMutation.isPending || !yamlText.trim()}>
                  <FileText className="h-4 w-4" aria-hidden="true" />
                  {createMutation.isPending ? "Validating…" : "Create draft"}
                </Button>
                {draftScenarioId ? (
                  <>
                    <span className="text-sm text-emerald-700 dark:text-emerald-300">
                      Draft created ({shortId(draftScenarioId)}). Publish to freeze it for experiments.
                    </span>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={publishMutation.isPending}
                      onClick={() => publishMutation.mutate(draftScenarioId)}
                    >
                      <Send className="h-4 w-4" aria-hidden="true" />
                      {publishMutation.isPending ? "Publishing…" : "Publish draft"}
                    </Button>
                  </>
                ) : null}
              </div>
              <FormError error={publishMutation.isError ? publishMutation.error : null} />
            </form>
          </CardContent>
        </Card>
      ) : (
        <UnauthorizedState message="Viewers cannot create or publish scenarios." />
      )}

      {scenariosQuery.isPending ? (
        <LoadingState message="Loading scenarios…" />
      ) : scenariosQuery.isError ? (
        <ErrorState error={scenariosQuery.error} onRetry={() => scenariosQuery.refetch()} />
      ) : !scenariosQuery.data || scenariosQuery.data.scenarios.length === 0 ? (
        <EmptyState title="No scenarios yet" description="Create a draft above, or seed the demo benchmark from Settings after sign-up." />
      ) : (
        <div className="space-y-4">
          <p className="text-sm text-slate-500 dark:text-slate-400">
            {scenariosQuery.data.scenarios.length} scenarios · published versions are immutable and pinnable in experiments.
          </p>
          {scenariosQuery.data.scenarios.map((scenario) => (
            <Card key={scenario.id}>
              <CardHeader>
                <CardTitle className="flex flex-wrap items-center gap-2 text-base">
                  <FileText className="h-4 w-4" aria-hidden="true" />
                  <span className="font-mono text-sm">{scenario.key}</span>
                  <CopyButton text={scenario.key} size="sm" />
                </CardTitle>
                <CardDescription>
                  {shortId(scenario.id)} · created {fmtDate(scenario.created_at)} · {scenario.versions.length} version(s)
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                {scenario.versions.map((v) => (
                  <ScenarioVersionCard key={v.id} version={v} />
                ))}
                {canEdit && scenario.versions.some((v) => v.status === "draft") ? (
                  <div className="flex items-center gap-2">
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={publishMutation.isPending}
                      onClick={() => publishMutation.mutate(scenario.id)}
                    >
                      <Send className="h-4 w-4" aria-hidden="true" />
                      Publish latest draft
                    </Button>
                    {publishMutation.isError ? <FormError error={publishMutation.error} /> : null}
                  </div>
                ) : null}
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
