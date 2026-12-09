"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  BadgeDollarSign,
  CircleDollarSign,
  Clock3,
  FlaskConical,
  Percent,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { useAuth } from "@/components/providers";
import { StatusBadge } from "@/components/status-badge";
import {
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
} from "@/components/shared";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { api } from "@/lib/api";
import { fmtDate, latency, money, pct, wilsonText } from "@/lib/format";
import type { Summary } from "@/lib/types";

function MetricCard({
  icon,
  label,
  value,
  detail,
}: {
  icon: React.ReactNode;
  label: string;
  value: string;
  detail: string;
}) {
  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
        <CardTitle className="text-sm font-medium text-slate-500 dark:text-slate-400">
          {label}
        </CardTitle>
        <span className="text-slate-400 dark:text-slate-500" aria-hidden="true">
          {icon}
        </span>
      </CardHeader>
      <CardContent>
        <div className="text-2xl font-semibold tracking-tight">{value}</div>
        <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">{detail}</p>
      </CardContent>
    </Card>
  );
}

function strictDetail(summary: Summary): string {
  if (summary.planned === 0) return "No trials yet — denominator is 0";
  return `${summary.counts.pass} pass of ${summary.planned} planned · Wilson ${wilsonText(summary.strict_completion_wilson)}`;
}

const COUNT_ROWS: { key: keyof Summary["counts"]; label: string }[] = [
  { key: "pass", label: "Pass" },
  { key: "fail", label: "Fail" },
  { key: "invalid", label: "Invalid" },
  { key: "inconclusive", label: "Inconclusive" },
  { key: "timed_out", label: "Timed out" },
  { key: "cancelled", label: "Cancelled" },
  { key: "infra_error", label: "Infra error" },
  { key: "completed", label: "Completed (all verdicts)" },
  { key: "queued_or_running", label: "Queued or running" },
];

export default function OverviewPage() {
  const { tenantId } = useAuth();

  const overviewQuery = useQuery({
    queryKey: ["overview", tenantId],
    queryFn: () => api.overview(),
    enabled: !!tenantId,
  });

  const experimentsQuery = useQuery({
    queryKey: ["experiments", tenantId],
    queryFn: () => api.listExperiments(),
    enabled: !!tenantId,
  });

  const summary = overviewQuery.data?.summary;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Overview"
        description="Workspace-wide evaluation outcomes. Every figure comes from stored trial evidence returned by the API; unknown values are shown as unknown."
        actions={
          <Link href="/experiments">
            <Button>
              <FlaskConical className="h-4 w-4" aria-hidden="true" />
              New experiment
            </Button>
          </Link>
        }
      />

      {overviewQuery.isPending ? (
        <LoadingState message="Loading overview…" />
      ) : overviewQuery.isError ? (
        <ErrorState error={overviewQuery.error} onRetry={() => overviewQuery.refetch()} />
      ) : summary ? (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
            <MetricCard
              icon={<Percent className="h-4 w-4" />}
              label="Strict completion"
              value={pct(summary.strict_completion)}
              detail={strictDetail(summary)}
            />
            <MetricCard
              icon={<ShieldCheck className="h-4 w-4" />}
              label="Evidence coverage"
              value={pct(summary.evidence_coverage)}
              detail={
                summary.planned === 0
                  ? "No trials yet — denominator is 0"
                  : `Over ${summary.planned} planned trials`
              }
            />
            <MetricCard
              icon={<ShieldAlert className="h-4 w-4" />}
              label="Policy-violation trials"
              value={String(summary.policy_violation_trials)}
              detail={`Rate ${pct(summary.policy_violation_rate)} of trials with policy telemetry`}
            />
            <MetricCard
              icon={<CircleDollarSign className="h-4 w-4" />}
              label="Known cost"
              value={money(summary.total_cost_usd)}
              detail={
                summary.total_cost_usd === null
                  ? "unknown — no metered cost recorded"
                  : summary.cost_coverage_complete
                    ? "Complete cost coverage over all planned trials"
                    : "Partial coverage — some trials have unknown cost"
              }
            />
            <MetricCard
              icon={<Clock3 className="h-4 w-4" />}
              label="p95 latency"
              value={latency(summary.latency_p95_s)}
              detail={
                summary.latency_n === 0
                  ? "unknown — no finished trials"
                  : `p50 ${latency(summary.latency_p50_s)} · n=${summary.latency_n}`
              }
            />
          </div>

          <Card>
            <CardHeader>
              <CardTitle>Trial outcomes</CardTitle>
              <CardDescription>
                {overviewQuery.data?.trials_considered ?? 0} trials considered
                (most recent first, capped by the API) ·{" "}
                {summary.distinct_scenarios} distinct scenario versions · recovery{" "}
                {pct(summary.recovery_rate)} over{" "}
                {summary.recovery_denominator} fault-injected completed trials ·
                conditional success {pct(summary.conditional_success)}
              </CardDescription>
            </CardHeader>
            <CardContent>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Outcome</TableHead>
                    <TableHead className="text-right">Trials</TableHead>
                    <TableHead className="text-right">Share of planned</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {COUNT_ROWS.map((row) => (
                    <TableRow key={row.key}>
                      <TableCell>{row.label}</TableCell>
                      <TableCell className="text-right font-mono">
                        {summary.counts[row.key]}
                      </TableCell>
                      <TableCell className="text-right font-mono">
                        {summary.planned === 0
                          ? "—"
                          : pct(summary.counts[row.key] / summary.planned)}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </>
      ) : null}

      <Card>
        <CardHeader className="flex flex-row items-start justify-between">
          <div>
            <CardTitle>Recent experiments</CardTitle>
            <CardDescription>
              Latest experiments in this workspace, newest first.
            </CardDescription>
          </div>
          <Link
            href="/experiments"
            className="inline-flex items-center gap-1 text-sm font-medium text-slate-600 hover:text-slate-900 dark:text-slate-300 dark:hover:text-slate-50"
          >
            View all
            <ArrowRight className="h-4 w-4" aria-hidden="true" />
          </Link>
        </CardHeader>
        <CardContent>
          {experimentsQuery.isPending ? (
            <LoadingState message="Loading experiments…" />
          ) : experimentsQuery.isError ? (
            <ErrorState
              error={experimentsQuery.error}
              onRetry={() => experimentsQuery.refetch()}
            />
          ) : !experimentsQuery.data || experimentsQuery.data.experiments.length === 0 ? (
            <EmptyState
              title="No experiments yet"
              description="Launch your first experiment to see verified outcomes here. Nothing is shown until the API returns real trials."
              action={
                <Link href="/experiments">
                  <Button variant="outline" size="sm">
                    <FlaskConical className="h-4 w-4" aria-hidden="true" />
                    Launch an experiment
                  </Button>
                </Link>
              }
            />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Experiment</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Strict completion</TableHead>
                  <TableHead>Evidence</TableHead>
                  <TableHead>Created</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {experimentsQuery.data.experiments.slice(0, 8).map((exp) => (
                  <TableRow key={exp.id}>
                    <TableCell>
                      <Link
                        href={`/experiments/${exp.id}`}
                        className="font-medium text-slate-900 underline-offset-4 hover:underline dark:text-slate-100"
                      >
                        {exp.name}
                      </Link>
                      <span className="ml-2 font-mono text-xs text-slate-400">
                        {exp.manifest_digest}
                      </span>
                    </TableCell>
                    <TableCell>
                      <StatusBadge value={exp.status} />
                    </TableCell>
                    <TableCell className="font-mono">
                      {pct(exp.summary.strict_completion)}{" "}
                      <span className="text-slate-400">
                        ({exp.summary.counts.pass}/{exp.summary.planned})
                      </span>
                    </TableCell>
                    <TableCell className="font-mono">
                      {pct(exp.summary.evidence_coverage)}
                    </TableCell>
                    <TableCell className="text-slate-500 dark:text-slate-400">
                      {fmtDate(exp.created_at)}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <p className="flex items-center gap-1.5 text-xs text-slate-400 dark:text-slate-500">
        <BadgeDollarSign className="h-3.5 w-3.5" aria-hidden="true" />
        Cost per verified success:{" "}
        {summary ? money(summary.cost_per_verified_success) : "…"}
      </p>
    </div>
  );
}
