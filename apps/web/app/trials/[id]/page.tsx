"use client";

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bot,
  CheckCircle2,
  GitBranch,
  History,
  Loader2,
  Play,
  RotateCcw,
  ShieldAlert,
  User,
  Wrench,
  XCircle,
} from "lucide-react";
import { useAuth } from "@/components/providers";
import {
  ErrorState,
  FormError,
  JsonView,
  LoadingState,
  MetaGrid,
  PageHeader,
} from "@/components/shared";
import { StatusBadge, VerdictBadge } from "@/components/status-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { fmtDate, latency, money, shortId } from "@/lib/format";
import type { TrialEvent } from "@/lib/types";

function laneFor(type: string): { label: string; Icon: typeof User } {
  if (type.startsWith("user_message")) return { label: "User", Icon: User };
  if (type.startsWith("agent_")) return { label: "Agent", Icon: Bot };
  if (type.startsWith("tool_") || type.startsWith("fault_") || type.startsWith("policy_") || type.startsWith("idempotency_"))
    return { label: "Tool gateway", Icon: Wrench };
  if (type.startsWith("state_") || type.startsWith("trial_terminal") || type.startsWith("evidence_"))
    return { label: "Verifier", Icon: ShieldAlert };
  return { label: "System", Icon: Loader2 };
}

function EventRow({
  event,
  selected,
  onSelect,
}: {
  event: TrialEvent;
  selected: boolean;
  onSelect: () => void;
}) {
  const { label, Icon } = laneFor(event.type);
  const isFault = event.type === "fault_triggered";
  const isDenied = event.type === "policy_denied";
  return (
    <li>
      <button
        type="button"
        onClick={onSelect}
        aria-pressed={selected}
        className={`flex w-full items-start gap-3 rounded-md border px-3 py-2 text-left text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900 dark:focus-visible:ring-slate-100 ${
          selected
            ? "border-slate-900 bg-slate-50 dark:border-slate-100 dark:bg-slate-800"
            : "border-transparent hover:bg-slate-50 dark:hover:bg-slate-800/60"
        }`}
      >
        <span className="mt-0.5 w-24 shrink-0 text-xs font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">
          <Icon className="mr-1 inline h-3.5 w-3.5 align-[-2px]" aria-hidden="true" />
          {label}
        </span>
        <span className="shrink-0 font-mono text-xs text-slate-400">#{event.seq}</span>
        <span className="min-w-0 flex-1">
          <span className="font-mono text-xs">{event.type}</span>
          {isFault ? (
            <span className="ml-2 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-medium text-amber-800 dark:bg-amber-950 dark:text-amber-200">
              fault triggered
            </span>
          ) : null}
          {isDenied ? (
            <span className="ml-2 rounded bg-red-100 px-1.5 py-0.5 text-[10px] font-medium text-red-800 dark:bg-red-950 dark:text-red-200">
              denied
            </span>
          ) : null}
          <span className="block truncate text-xs text-slate-500 dark:text-slate-400">
            {safePreview(event.payload)}
          </span>
        </span>
      </button>
    </li>
  );
}

function safePreview(payload: Record<string, unknown>): string {
  const text = payload.text || payload.operation || payload.error || payload.rule || payload.kind || "";
  if (typeof text === "string" && text) return text;
  try {
    return JSON.stringify(payload).slice(0, 160);
  } catch {
    return "";
  }
}

export default function TrialDetailPage() {
  const params = useParams();
  const trialId = String(params.id || "");
  const { tenantId, role } = useAuth();
  const queryClient = useQueryClient();
  const canEdit = role === "owner" || role === "editor";
  const [selectedSeq, setSelectedSeq] = React.useState<number | null>(null);
  const [actionNote, setActionNote] = React.useState<string | null>(null);

  const trialQuery = useQuery({
    queryKey: ["trial", tenantId, trialId],
    queryFn: () => api.getTrial(trialId),
    enabled: !!tenantId && !!trialId,
  });
  const eventsQuery = useQuery({
    queryKey: ["trialEvents", tenantId, trialId],
    queryFn: () => api.getTrialEvents(trialId),
    enabled: !!tenantId && !!trialId,
  });
  const evidenceQuery = useQuery({
    queryKey: ["trialEvidence", tenantId, trialId],
    queryFn: () => api.getTrialEvidence(trialId),
    enabled: !!tenantId && !!trialId,
  });

  const replayRecorded = useMutation({
    mutationFn: () => api.replayTrial(trialId, "recorded"),
    onSuccess: (res) => {
      const r = res as { note?: string; events?: number };
      setActionNote(`Recorded replay returned ${r.events ?? "?"} events. ${r.note || ""} No live tools were called.`);
      queryClient.invalidateQueries({ queryKey: ["trialEvidence", tenantId, trialId] });
    },
  });
  const replayReexecute = useMutation({
    mutationFn: () => api.replayTrial(trialId, "reexecute"),
    onSuccess: (res) => {
      const r = res as { experiment_id?: string };
      setActionNote(
        r.experiment_id ? `Reexecution queued as a new experiment: ${r.experiment_id}` : "Reexecution queued.",
      );
    },
  });
  const cloneMutation = useMutation({
    mutationFn: () => api.cloneRegression(trialId),
    onSuccess: (created) => {
      setActionNote(
        `Regression scenario published: ${created.spec ? String((created.spec as Record<string, unknown>).id || "") : created.id}. Find it under Scenarios.`,
      );
      queryClient.invalidateQueries({ queryKey: ["scenarios"] });
    },
  });

  const trial = trialQuery.data;
  const events = eventsQuery.data?.events || [];
  const selectedEvent = events.find((e) => e.seq === selectedSeq) || null;
  const evidence = evidenceQuery.data;

  return (
    <div className="space-y-6">
      <PageHeader
        title={trial ? `Trial ${shortId(trial.id, 12)}` : "Trial"}
        description="Transcript, state diff and predicate evidence from stored trial artifacts. The agent's own words never decide the verdict."
        actions={
          trial ? (
            <Link href={`/experiments/${trial.experiment_id}`}>
              <Button variant="outline" size="sm">Back to experiment</Button>
            </Link>
          ) : undefined
        }
      />

      {trialQuery.isPending ? (
        <LoadingState message="Loading trial…" />
      ) : trialQuery.isError ? (
        <ErrorState error={trialQuery.error} onRetry={() => trialQuery.refetch()} />
      ) : trial ? (
        <>
          <Card>
            <CardContent className="space-y-3 pt-4">
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge value={trial.status} />
                <VerdictBadge verdict={trial.verdict} />
                {trial.fault_injected ? <Badge variant="warning">fault-injected scenario</Badge> : null}
              </div>
              <MetaGrid
                items={[
                  { label: "Experiment", value: shortId(trial.experiment_id, 12) },
                  { label: "Agent version", value: shortId(trial.agent_version_id, 12) },
                  { label: "Scenario version", value: shortId(trial.scenario_version_id, 12) },
                  { label: "Seed / replicate", value: `${trial.seed} / ${trial.replicate}` },
                  { label: "Attempt", value: trial.attempt_no != null ? `#${trial.attempt_no}` : "—" },
                  { label: "Evidence complete", value: trial.evidence_complete ? "yes" : "no" },
                  { label: "Policy violations", value: String(trial.policy_violations) },
                  { label: "Cost", value: money(trial.cost_usd) },
                  { label: "Latency", value: latency(trial.latency_s) },
                  { label: "Created", value: fmtDate(trial.created_at) },
                  { label: "Manifest", value: <span className="font-mono text-xs">{shortId(trial.manifest_digest, 16)}</span> },
                ]}
              />
              {canEdit ? (
                <div className="flex flex-wrap gap-2 pt-1">
                  <Button variant="outline" size="sm" disabled={replayRecorded.isPending} onClick={() => replayRecorded.mutate()}>
                    <History className="h-4 w-4" aria-hidden="true" />
                    {replayRecorded.isPending ? "Replaying…" : "Recorded replay"}
                  </Button>
                  <Button variant="outline" size="sm" disabled={replayReexecute.isPending} onClick={() => replayReexecute.mutate()}>
                    <Play className="h-4 w-4" aria-hidden="true" />
                    {replayReexecute.isPending ? "Queueing…" : "Re-execute fresh"}
                  </Button>
                  <Button variant="outline" size="sm" disabled={cloneMutation.isPending} onClick={() => cloneMutation.mutate()}>
                    <GitBranch className="h-4 w-4" aria-hidden="true" />
                    {cloneMutation.isPending ? "Cloning…" : "Clone as regression"}
                  </Button>
                </div>
              ) : null}
              {actionNote ? (
                <p role="status" className="rounded-md border border-emerald-300 bg-emerald-50 px-3 py-2 text-sm text-emerald-900 dark:border-emerald-900 dark:bg-emerald-950/60 dark:text-emerald-200">
                  {actionNote}
                </p>
              ) : null}
              <FormError error={replayRecorded.isError ? replayRecorded.error : null} />
              <FormError error={replayReexecute.isError ? replayReexecute.error : null} />
              <FormError error={cloneMutation.isError ? cloneMutation.error : null} />
            </CardContent>
          </Card>

          <div className="grid gap-4 xl:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Timeline</CardTitle>
                <CardDescription>
                  {events.length} events on the latest attempt, grouped by actor lane. Select an event to inspect its payload.
                </CardDescription>
              </CardHeader>
              <CardContent>
                {eventsQuery.isPending ? (
                  <LoadingState message="Loading events…" />
                ) : eventsQuery.isError ? (
                  <ErrorState error={eventsQuery.error} onRetry={() => eventsQuery.refetch()} />
                ) : events.length === 0 ? (
                  <p className="py-6 text-center text-sm text-slate-500 dark:text-slate-400">
                    No events recorded for this trial yet.
                  </p>
                ) : (
                  <ol className="max-h-[32rem] space-y-1 overflow-y-auto pr-1">
                    {events.map((e) => (
                      <EventRow
                        key={e.seq}
                        event={e}
                        selected={selectedSeq === e.seq}
                        onSelect={() => setSelectedSeq(e.seq)}
                      />
                    ))}
                  </ol>
                )}
                {selectedEvent ? (
                  <div className="mt-3">
                    <p className="mb-1 text-xs font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">
                      Event #{selectedEvent.seq} · {selectedEvent.type} · {fmtDate(selectedEvent.created_at)}
                    </p>
                    <JsonView data={selectedEvent.payload} maxHeight="max-h-64" />
                  </div>
                ) : null}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="text-base">Predicate evidence</CardTitle>
                <CardDescription>
                  Independent checks over frozen state. Expected values are shown only when your role may see hidden checks.
                </CardDescription>
              </CardHeader>
              <CardContent>
                {evidenceQuery.isPending ? (
                  <LoadingState message="Loading evidence…" />
                ) : evidenceQuery.isError ? (
                  <ErrorState error={evidenceQuery.error} onRetry={() => evidenceQuery.refetch()} />
                ) : !evidence || evidence.predicates.length === 0 ? (
                  <p className="py-6 text-center text-sm text-slate-500 dark:text-slate-400">
                    {evidence?.reason || "No predicate results stored for this trial."}
                  </p>
                ) : (
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Predicate</TableHead>
                        <TableHead>Status</TableHead>
                        <TableHead>Actual</TableHead>
                        <TableHead>Expected</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {evidence.predicates.map((p) => (
                        <TableRow key={p.predicate_id}>
                          <TableCell className="font-mono text-xs">{p.predicate_id}{p.required ? "" : " (optional)"}</TableCell>
                          <TableCell>
                            <span className="inline-flex items-center gap-1 text-xs">
                              {p.status === "pass" ? (
                                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" aria-hidden="true" />
                              ) : p.status === "fail" ? (
                                <XCircle className="h-3.5 w-3.5 text-red-600" aria-hidden="true" />
                              ) : (
                                <ShieldAlert className="h-3.5 w-3.5 text-amber-600" aria-hidden="true" />
                              )}
                              {p.status}
                            </span>
                            {p.detail ? <span className="block text-xs text-slate-500 dark:text-slate-400">{p.detail}</span> : null}
                          </TableCell>
                          <TableCell className="font-mono text-xs">{p.actual ?? "hidden"}</TableCell>
                          <TableCell className="font-mono text-xs">{p.expected ?? "hidden"}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                )}
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">State diff</CardTitle>
              <CardDescription>Row-level changes between the initial fixture snapshot and frozen final state.</CardDescription>
            </CardHeader>
            <CardContent>
              {!evidence || evidence.state_diff.length === 0 ? (
                <p className="py-4 text-sm text-slate-500 dark:text-slate-400">
                  No state changes recorded{evidence?.reason ? ` (${evidence.reason})` : ""}.
                </p>
              ) : (
                <div className="space-y-4">
                  {Array.from(new Set(evidence.state_diff.map((d) => d.table))).map((table) => (
                    <div key={table}>
                      <h3 className="mb-1 font-mono text-sm font-medium">{table}</h3>
                      <ul className="space-y-1">
                        {evidence.state_diff
                          .filter((d) => d.table === table)
                          .map((d, i) => (
                            <li key={`${String(d.id)}-${i}`} className="flex flex-wrap items-center gap-2 text-sm">
                              <Badge variant={d.kind === "added" ? "success" : d.kind === "removed" ? "destructive" : "warning"}>
                                {d.kind}
                              </Badge>
                              <span className="font-mono text-xs">{String(d.id)}</span>
                              {d.after ? <JsonView data={d.after} className="max-w-full" maxHeight="max-h-32" /> : null}
                              {d.before && d.kind === "changed" ? (
                                <span className="text-xs text-slate-500 dark:text-slate-400">
                                  before: {JSON.stringify(d.before)}
                                </span>
                              ) : null}
                            </li>
                          ))}
                      </ul>
                    </div>
                  ))}
                </div>
              )}
              {evidence && evidence.policy_decisions && evidence.policy_decisions.length > 0 ? (
                <div className="mt-5">
                  <h3 className="mb-2 flex items-center gap-2 text-sm font-medium">
                    <ShieldAlert className="h-4 w-4 text-red-500" aria-hidden="true" /> Policy decisions
                  </h3>
                  <ul className="space-y-1 text-sm">
                    {evidence.policy_decisions.map((d, i) => (
                      <li key={i} className="flex flex-wrap gap-x-3">
                        <span className="font-mono text-xs">#{d.seq}</span>
                        <span className="font-mono text-xs">{d.rule}</span>
                        <Badge variant="destructive">{d.action}</Badge>
                        <span className="text-slate-600 dark:text-slate-300">{d.reason}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
              <p className="mt-4 flex items-center gap-1.5 text-xs text-slate-400">
                <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                Re-execution runs a brand-new attempt from the initial state; outcomes may differ from the recording.
              </p>
            </CardContent>
          </Card>
        </>
      ) : null}
    </div>
  );
}
