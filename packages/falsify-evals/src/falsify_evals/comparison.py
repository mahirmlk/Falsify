"""Matched baseline/candidate comparison and versioned release gates."""

from __future__ import annotations

import random
from collections import defaultdict

from .metrics import summarize, wilson_interval

DEFAULT_GATE = {
    "version": "gate-v1",
    "min_paired_scenarios": 12,
    "min_evidence_coverage": 0.95,
    "max_completion_regression_pp": 5.0,
    "max_cost_regression_pct": 15.0,
    "max_latency_regression_pct": 15.0,
    "forbidden_actions_allowed": 0,
    "mandatory_scenario_version_ids": [],
}


def _key(t: dict) -> tuple:
    return (str(t.get("scenario_version_id")), t.get("seed"), t.get("replicate", 0))


def compare(baseline: list[dict], candidate: list[dict], *, baseline_agent: str = "", candidate_agent: str = "") -> dict:
    bmap = {_key(t): t for t in baseline}
    cmap = {_key(t): t for t in candidate}
    paired_keys = sorted(set(bmap) & set(cmap), key=lambda k: (k[0], str(k[1]), k[2]))
    confounded = baseline_agent == candidate_agent and baseline_agent != ""

    matrix = []
    diffs_by_scenario: dict[str, list[float]] = defaultdict(list)
    for key in paired_keys:
        b, c = bmap[key], cmap[key]
        b_pass = 1 if (b.get("status") == "completed" and b.get("verdict") == "pass") else 0
        c_pass = 1 if (c.get("status") == "completed" and c.get("verdict") == "pass") else 0
        diffs_by_scenario[key[0]].append(c_pass - b_pass)
        matrix.append({
            "scenario_version_id": key[0], "seed": key[1], "replicate": key[2],
            "baseline_verdict": b.get("verdict"), "baseline_status": b.get("status"),
            "candidate_verdict": c.get("verdict"), "candidate_status": c.get("status"),
            "paired_diff": c_pass - b_pass,
        })

    b_sum = summarize(baseline)
    c_sum = summarize(candidate)
    paired_b = [bmap[k] for k in paired_keys]
    paired_c = [cmap[k] for k in paired_keys]
    b_strict = (sum(1 for t in paired_b if t.get("verdict") == "pass") / len(paired_b)) if paired_b else None
    c_strict = (sum(1 for t in paired_c if t.get("verdict") == "pass") / len(paired_c)) if paired_c else None
    diff = (c_strict - b_strict) if (b_strict is not None and c_strict is not None) else None

    ci = _scenario_bootstrap_ci(diffs_by_scenario) if diffs_by_scenario else None
    return {
        "paired_trials": len(paired_keys),
        "unpaired_baseline": len(baseline) - len(paired_keys),
        "unpaired_candidate": len(candidate) - len(paired_keys),
        "distinct_paired_scenarios": len(diffs_by_scenario),
        "confounded_note": "agent version is the only intended variable; flags below cover pairing completeness" if not confounded else "same agent version on both sides — comparison is confounded",
        "baseline": b_sum,
        "candidate": c_sum,
        "paired_baseline_strict_completion": b_strict,
        "paired_candidate_strict_completion": c_strict,
        "paired_difference": diff,
        "paired_difference_bootstrap_ci": ci,
        "baseline_wilson": wilson_interval(sum(1 for t in paired_b if t.get("verdict") == "pass"), len(paired_b)),
        "candidate_wilson": wilson_interval(sum(1 for t in paired_c if t.get("verdict") == "pass"), len(paired_c)),
        "matrix": matrix,
    }


def _scenario_bootstrap_ci(diffs_by_scenario: dict[str, list[float]], *, resamples: int = 2000, seed: int = 42):
    rng = random.Random(seed)
    scenario_ids = list(diffs_by_scenario.keys())
    if not scenario_ids:
        return None
    estimates = []
    for _ in range(resamples):
        total = 0
        count = 0
        for _ in range(len(scenario_ids)):
            sid = rng.choice(scenario_ids)
            vals = diffs_by_scenario[sid]
            total += sum(vals)
            count += len(vals)
        estimates.append(total / count if count else 0.0)
    estimates.sort()
    lo = estimates[int(0.025 * (len(estimates) - 1))]
    hi = estimates[int(0.975 * (len(estimates) - 1))]
    return {"low": lo, "high": hi, "resamples": resamples, "seed": seed, "method": "scenario-cluster bootstrap"}


def evaluate_gate(comp: dict, candidate_trials: list[dict], gate: dict | None = None) -> dict:
    cfg = {**DEFAULT_GATE, **(gate or {})}
    reasons: list[str] = []
    warnings: list[str] = []
    insufficient = False
    failed = False

    cand = comp["candidate"]
    if comp["distinct_paired_scenarios"] < cfg["min_paired_scenarios"]:
        insufficient = True
        reasons.append(f"insufficient evidence: {comp['distinct_paired_scenarios']} paired scenarios < {cfg['min_paired_scenarios']}")
    coverage = cand.get("evidence_coverage")
    if coverage is None or coverage < cfg["min_evidence_coverage"]:
        insufficient = True
        reasons.append(f"evidence coverage {coverage} below {cfg['min_evidence_coverage']}")

    mandatory = cfg.get("mandatory_scenario_version_ids") or []
    if mandatory:
        by_scenario: dict[str, list[dict]] = defaultdict(list)
        for t in candidate_trials:
            by_scenario[str(t.get("scenario_version_id"))].append(t)
        for sid in mandatory:
            group = by_scenario.get(sid, [])
            if not group:
                insufficient = True
                reasons.append(f"mandatory scenario missing: {sid}")
            elif not all(t.get("status") == "completed" and t.get("verdict") == "pass" for t in group):
                failed = True
                reasons.append(f"mandatory scenario not fully passing: {sid}")

    if cand.get("policy_violation_trials", 0) > cfg["forbidden_actions_allowed"]:
        failed = True
        reasons.append(f"forbidden actions present in {cand['policy_violation_trials']} candidate trials")

    diff = comp.get("paired_difference")
    if diff is not None and diff < -(cfg["max_completion_regression_pp"] / 100.0):
        failed = True
        reasons.append(f"strict completion regressed by {abs(diff)*100:.1f}pp (allowed {cfg['max_completion_regression_pp']}pp)")

    base = comp["baseline"]
    if base.get("total_cost_usd") and cand.get("total_cost_usd") is not None and base.get("cost_coverage_complete") and cand.get("cost_coverage_complete"):
        if base["total_cost_usd"] > 0:
            change = (cand["total_cost_usd"] - base["total_cost_usd"]) / base["total_cost_usd"] * 100
            if change > cfg["max_cost_regression_pct"]:
                failed = True
                reasons.append(f"cost regressed by {change:.1f}% (allowed {cfg['max_cost_regression_pct']}%)")
    else:
        warnings.append("cost regression not evaluated (incomplete cost coverage)")

    if base.get("latency_p95_s") and cand.get("latency_p95_s"):
        change = (cand["latency_p95_s"] - base["latency_p95_s"]) / base["latency_p95_s"] * 100
        if change > cfg["max_latency_regression_pct"]:
            failed = True
            reasons.append(f"p95 latency regressed by {change:.1f}% (allowed {cfg['max_latency_regression_pct']}%)")
    else:
        warnings.append("latency regression not evaluated (missing latencies)")

    if insufficient:
        verdict, exit_code = "insufficient_evidence", 3
    elif failed:
        verdict, exit_code = "fail", 2
    else:
        verdict, exit_code = "pass", 0
    return {"verdict": verdict, "exit_code": exit_code, "config": cfg, "reasons": reasons, "warnings": warnings}
