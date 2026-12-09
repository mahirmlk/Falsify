"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, Plus } from "lucide-react";
import { useAuth } from "@/components/providers";
import {
  EmptyState,
  ErrorState,
  FormError,
  JsonView,
  LoadingState,
  PageHeader,
  UnauthorizedState,
} from "@/components/shared";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input, Label, NativeSelect, Textarea } from "@/components/ui/input";
import { api } from "@/lib/api";
import { fmtDate, shortId } from "@/lib/format";
import type { Agent } from "@/lib/types";

const ADAPTER_KINDS = [
  "reference",
  "oracle",
  "noop",
  "false-success",
  "duplicate-retry",
  "wrong-amount",
  "http",
  "llm",
];

function VersionForm({ agent }: { agent: Agent }) {
  const queryClient = useQueryClient();
  const [configText, setConfigText] = React.useState("{}");
  const [modelId, setModelId] = React.useState("");
  const [error, setError] = React.useState<unknown>(null);

  const mutation = useMutation({
    mutationFn: async () => {
      let config: Record<string, unknown> = {};
      const trimmed = configText.trim();
      if (trimmed) {
        const parsed: unknown = JSON.parse(trimmed);
        if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
          throw new Error("Config must be a JSON object.");
        }
        config = parsed as Record<string, unknown>;
      }
      return api.createAgentVersion(agent.id, config, modelId.trim() || null);
    },
    onSuccess: () => {
      setError(null);
      queryClient.invalidateQueries({ queryKey: ["agents"] });
    },
    onError: (err) => setError(err),
  });

  return (
    <form
      className="space-y-2 border-t border-slate-200 pt-3 dark:border-slate-800"
      onSubmit={(e) => {
        e.preventDefault();
        setError(null);
        mutation.mutate();
      }}
    >
      <p className="text-sm font-medium text-slate-800 dark:text-slate-100">
        Add immutable version
      </p>
      <div className="space-y-1.5">
        <Label htmlFor={`cfg-${agent.id}`}>Config (JSON)</Label>
        <Textarea
          id={`cfg-${agent.id}`}
          value={configText}
          onChange={(e) => setConfigText(e.target.value)}
          rows={3}
          className="font-mono text-xs"
          placeholder='{"target_status": "resolved"}'
        />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor={`model-${agent.id}`}>Model ID (optional)</Label>
        <Input
          id={`model-${agent.id}`}
          value={modelId}
          onChange={(e) => setModelId(e.target.value)}
          placeholder="provider/model-name"
        />
      </div>
      <FormError error={error} />
      <Button type="submit" size="sm" disabled={mutation.isPending}>
        {mutation.isPending ? "Freezing version…" : "Create version"}
      </Button>
    </form>
  );
}

export default function AgentsPage() {
  const { tenantId, role } = useAuth();
  const queryClient = useQueryClient();
  const [name, setName] = React.useState("");
  const [kind, setKind] = React.useState("reference");
  const [formError, setFormError] = React.useState<unknown>(null);
  const canEdit = role === "owner" || role === "editor";

  const agentsQuery = useQuery({
    queryKey: ["agents", tenantId],
    queryFn: () => api.listAgents(),
    enabled: !!tenantId,
  });

  const createMutation = useMutation({
    mutationFn: () => api.createAgent(name.trim(), kind),
    onSuccess: () => {
      setFormError(null);
      setName("");
      queryClient.invalidateQueries({ queryKey: ["agents"] });
    },
    onError: (err) => setFormError(err),
  });

  return (
    <div className="space-y-6">
      <PageHeader
        title="Agents"
        description="Registered agent adapters and their immutable versions. A version freezes adapter kind, config and model identity; experiments pin exact versions."
      />

      {agentsQuery.isPending ? (
        <LoadingState message="Loading agents…" />
      ) : agentsQuery.isError ? (
        <ErrorState error={agentsQuery.error} onRetry={() => agentsQuery.refetch()} />
      ) : !agentsQuery.data || agentsQuery.data.agents.length === 0 ? (
        <EmptyState
          title="No agents yet"
          description="Register an agent below. Demo agents are seeded automatically for a new workspace."
        />
      ) : (
        <div className="space-y-4">
          {agentsQuery.data.agents.map((agent) => (
            <Card key={agent.id}>
              <CardHeader>
                <CardTitle className="flex flex-wrap items-center gap-2 text-base">
                  <Bot className="h-4 w-4" aria-hidden="true" />
                  {agent.name}
                  <span className="font-mono text-xs font-normal text-slate-500 dark:text-slate-400">
                    {agent.adapter_kind} · {shortId(agent.id)} · created {fmtDate(agent.created_at)}
                  </span>
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                {agent.versions.length === 0 ? (
                  <p className="text-sm text-slate-500 dark:text-slate-400">
                    No versions yet. Add one to make this agent runnable.
                  </p>
                ) : (
                  <ul className="space-y-3">
                    {agent.versions.map((v) => (
                      <li
                        key={v.id}
                        className="rounded-md border border-slate-200 p-3 dark:border-slate-800"
                      >
                        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 text-sm">
                          <span className="font-medium">v{v.version_no}</span>
                          <span className="font-mono text-xs text-slate-500 dark:text-slate-400">
                            {shortId(v.id)}
                          </span>
                          <span className="font-mono text-xs text-slate-500 dark:text-slate-400" title={v.config_hash}>
                            config {shortId(v.config_hash, 16)}
                          </span>
                          <span className="text-xs text-slate-500 dark:text-slate-400">
                            metering: {v.metering_coverage}
                          </span>
                          {v.model_id ? (
                            <span className="font-mono text-xs text-slate-500 dark:text-slate-400">
                              model {v.model_id}
                            </span>
                          ) : null}
                          <span className="text-xs text-slate-400">{fmtDate(v.created_at)}</span>
                        </div>
                        {Object.keys(v.config || {}).length > 0 ? (
                          <JsonView data={v.config} className="mt-2" maxHeight="max-h-40" />
                        ) : null}
                      </li>
                    ))}
                  </ul>
                )}
                {canEdit ? <VersionForm agent={agent} /> : null}
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {canEdit ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Register agent</CardTitle>
            <CardDescription>
              Creates the registry entry only. Add a version above to freeze its config.
              HTTP and LLM adapters are opt-in and depend on worker-side configuration.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form
              className="flex flex-wrap items-end gap-3"
              onSubmit={(e) => {
                e.preventDefault();
                setFormError(null);
                createMutation.mutate();
              }}
            >
              <div className="min-w-52 flex-1 space-y-1.5">
                <Label htmlFor="agent-name">Name</Label>
                <Input
                  id="agent-name"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="my-support-agent"
                  required
                />
              </div>
              <div className="w-52 space-y-1.5">
                <Label htmlFor="agent-kind">Adapter kind</Label>
                <NativeSelect id="agent-kind" value={kind} onChange={(e) => setKind(e.target.value)}>
                  {ADAPTER_KINDS.map((k) => (
                    <option key={k} value={k}>
                      {k}
                    </option>
                  ))}
                </NativeSelect>
              </div>
              <Button type="submit" disabled={createMutation.isPending || !name.trim()}>
                <Plus className="h-4 w-4" aria-hidden="true" />
                {createMutation.isPending ? "Registering…" : "Register"}
              </Button>
            </form>
            <div className="mt-3">
              <FormError error={formError} />
            </div>
          </CardContent>
        </Card>
      ) : (
        <UnauthorizedState message="Viewers cannot register agents or freeze versions. Ask an editor or owner." />
      )}
    </div>
  );
}
