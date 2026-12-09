"use client";

import {
  AlertOctagon,
  AlertTriangle,
  Ban,
  CheckCircle2,
  CircleDashed,
  Clock,
  HelpCircle,
  Loader2,
  ServerCrash,
  ShieldAlert,
  TimerOff,
  XCircle,
} from "lucide-react";
import { Badge, type BadgeVariant } from "@/components/ui/badge";

/**
 * Status is always text + icon, never color alone.
 * Covers trial verdicts, trial/experiment statuses, predicate
 * results and gate verdicts returned by the API.
 */
export function StatusBadge({
  value,
  label,
}: {
  value: string | null | undefined;
  label?: string;
}) {
  const v = (value || "").toLowerCase();
  const text = label || value || "none";

  let variant: BadgeVariant = "secondary";
  let Icon = CircleDashed;

  switch (v) {
    case "pass":
    case "passed":
      variant = "success";
      Icon = CheckCircle2;
      break;
    case "fail":
    case "failed":
      variant = "destructive";
      Icon = XCircle;
      break;
    case "error":
      variant = "destructive";
      Icon = AlertOctagon;
      break;
    case "invalid":
      variant = "warning";
      Icon = AlertTriangle;
      break;
    case "inconclusive":
      variant = "warning";
      Icon = HelpCircle;
      break;
    case "completed":
      variant = "success";
      Icon = CheckCircle2;
      break;
    case "running":
    case "provisioning":
    case "verifying":
      variant = "info";
      Icon = Loader2;
      break;
    case "queued":
      variant = "secondary";
      Icon = Clock;
      break;
    case "timed_out":
      variant = "warning";
      Icon = TimerOff;
      break;
    case "cancelled":
      variant = "secondary";
      Icon = Ban;
      break;
    case "infra_error":
      variant = "destructive";
      Icon = ServerCrash;
      break;
    case "draft":
      variant = "outline";
      Icon = CircleDashed;
      break;
    case "published":
      variant = "success";
      Icon = CheckCircle2;
      break;
    case "archived":
      variant = "outline";
      Icon = Ban;
      break;
    case "insufficient_evidence":
      variant = "warning";
      Icon = ShieldAlert;
      break;
    default:
      variant = "secondary";
      Icon = CircleDashed;
  }

  return (
    <Badge variant={variant}>
      <Icon
        className={`h-3.5 w-3.5 ${v === "running" || v === "provisioning" || v === "verifying" ? "animate-spin" : ""}`}
        aria-hidden="true"
      />
      {text}
    </Badge>
  );
}

export function VerdictBadge({ verdict }: { verdict: string | null | undefined }) {
  return <StatusBadge value={verdict} label={verdict || "no verdict"} />;
}
