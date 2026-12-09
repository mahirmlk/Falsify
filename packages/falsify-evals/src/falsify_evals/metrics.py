"""Experiment metrics with explicit denominators (see docs/EVALS.md)."""

from __future__ import annotations

import math
from collections import defaultdict


def percentile(values: list[float], p: float) -> float | None:
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    if len(vals) == 1:
        return vals[0]
    rank = (p / 100) * (len(vals) - 1)
    lo = math.floor(rank)
    hi = math.ceil(rank)
    if lo == hi:
        return vals[int(rank)]
    return vals[lo] + (vals[hi] - vals[lo]) * (rank - lo)


def wilson_interval(successes: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    if n == 0:
        return None
    phat = successes / n
    denom = 1 + z * z / n
    center = (phat + z * z / (2 * n)) / denom
    half = z * math.sqrt((phat * (1 - phat) + z * z / (4 * n)) / n) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def summarize(trials: list[dict]) -> dict:
    """Trial dicts: status, verdict, scenario_version_id, fault_injected,
    policy_violations (int), evidence_complete (bool), cost_usd (float|None), latency_s."""
    planned = len(trials)
    counts = {"completed": 0, "pass": 0, "fail": 0, "invalid": 0, "inconclusive": 0,
              "timed_out": 0, "cancelled": 0, "infra_error": 0, "queued_or_running": 0}
    for t in trials:
        status = t.get("status", "queued")
        if status == "completed":
            counts["completed"] += 1
            verdict = t.get("verdict") or "inconclusive"
            counts[verdict] = counts.get(verdict, 0) + 1
        elif status in counts:
            counts[status] += 1
        else:
            counts["queued_or_running"] += 1

    passes, fails = counts["pass"], counts["fail"]
    strict = (passes / planned) if planned else None
    conditional = (passes / (passes + fails)) if (passes + fails) else None
    evidence_ok = sum(1 for t in trials if t.get("evidence_complete"))
    coverage = (evidence_ok / planned) if planned else None

    with_policy_telemetry = [t for t in trials if t.get("policy_telemetry") is not None]
    policy_rate = None
    if with_policy_telemetry:
        policy_rate = sum(1 for t in with_policy_telemetry if t.get("policy_violations")) / len(with_policy_telemetry)

    fault_trials = [t for t in trials if t.get("fault_injected") and t.get("status") == "completed" and t.get("verdict") in ("pass", "fail")]
    recovery = (sum(1 for t in fault_trials if t.get("verdict") == "pass") / len(fault_trials)) if fault_trials else None

    known_costs = [t["cost_usd"] for t in trials if t.get("cost_usd") is not None]
    total_cost = sum(known_costs) if known_costs else None
    cost_complete = planned > 0 and len(known_costs) == planned
    cost_per_success = (total_cost / passes) if (passes and total_cost is not None) else None

    latencies = [t["latency_s"] for t in trials if t.get("latency_s") is not None]
    return {
        "planned": planned,
        "counts": counts,
        "strict_completion": strict,
        "strict_completion_wilson": wilson_interval(passes, planned),
        "conditional_success": conditional,
        "evidence_coverage": coverage,
        "policy_violation_rate": policy_rate,
        "policy_violation_trials": sum(1 for t in trials if t.get("policy_violations")),
        "recovery_rate": recovery,
        "recovery_denominator": len(fault_trials),
        "total_cost_usd": total_cost,
        "cost_coverage_complete": cost_complete,
        "cost_per_verified_success": cost_per_success,
        "latency_p50_s": percentile(latencies, 50),
        "latency_p95_s": percentile(latencies, 95),
        "latency_n": len(latencies),
        "distinct_scenarios": len({t.get("scenario_version_id") for t in trials}),
    }


def all_pass_at_k(trials: list[dict], k: int) -> dict:
    """Empirical all-pass@k over scenarios with exactly k planned repetitions."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for t in trials:
        groups[str(t.get("scenario_version_id"))].append(t)
    eligible = {sid: g for sid, g in groups.items() if len(g) == k}
    passed = sum(1 for g in eligible.values() if all(t.get("verdict") == "pass" and t.get("status") == "completed" for t in g))
    return {
        "k": k,
        "scenarios_considered": len(eligible),
        "scenarios_all_pass": passed,
        "all_pass_at_k": (passed / len(eligible)) if eligible else None,
        "scenarios_excluded_missing_or_extra": len(groups) - len(eligible),
    }
