"""Serializers, trial metric dicts, seeding and export builders."""

from __future__ import annotations

import json
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

import yaml
from falsify_core import db as dbmod
from falsify_core.contracts import digest_of
from falsify_core.scenario import ScenarioSpec
from falsify_envs.schemas import builtin_environments
from falsify_envs.validation import validate_scenario
from falsify_evals.verifier import state_diff
from sqlalchemy.orm import Session

BUILTIN_AGENTS = [
    ("reference-agent", "reference", {}),
    ("oracle-agent", "oracle", {}),
    ("noop-agent", "noop", {}),
    ("false-success-agent", "false-success", {}),
    ("duplicate-retry-agent", "duplicate-retry", {}),
    ("wrong-amount-agent", "reference", {"amount_mode": "fraction", "amount_fraction": 0.5}),
]


def seed_environments(db: Session) -> None:
    for schema in builtin_environments():
        existing = db.query(dbmod.EnvironmentVersion).filter_by(digest=schema["digest"]).one_or_none()
        if existing is None:
            db.add(dbmod.EnvironmentVersion(tenant_id=None, domain=schema["domain"], version=schema["version"],
                                             schema=schema, digest=schema["digest"]))
    db.commit()


def seed_tenant(db: Session, tenant_id: str, user_id: str, benchmark_dir: str = "benchmarks/scenarios") -> dict:
    created_agents = 0
    for name, kind, config in BUILTIN_AGENTS:
        agent = db.query(dbmod.Agent).filter_by(tenant_id=tenant_id, name=name).one_or_none()
        if agent is None:
            agent = dbmod.Agent(tenant_id=tenant_id, name=name, adapter_kind=kind)
            db.add(agent)
            db.flush()
            created_agents += 1
            db.add(dbmod.AgentVersion(tenant_id=tenant_id, agent_id=agent.id, version_no=1, config=config,
                                      config_hash=digest_of(config), model_id=None,
                                      metering_coverage="complete_local"))
    scenarios = 0
    skipped = 0
    bdir = Path(benchmark_dir)
    if bdir.exists():
        for path in sorted(bdir.glob("*.yaml")):
            try:
                spec = ScenarioSpec.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
            except Exception:
                skipped += 1
                continue
            if validate_scenario(spec):
                skipped += 1
                continue
            existing = db.query(dbmod.Scenario).filter_by(tenant_id=tenant_id, key=spec.id).one_or_none()
            if existing is not None:
                continue
            scenario = dbmod.Scenario(tenant_id=tenant_id, key=spec.id, created_by=user_id)
            db.add(scenario)
            db.flush()
            db.add(dbmod.ScenarioVersion(
                tenant_id=tenant_id, scenario_id=scenario.id, version_no=spec.version, status="published",
                family=spec.family, split=spec.split, environment=spec.environment,
                visible=spec.visible.model_dump(mode="json"), hidden=spec.hidden.model_dump(mode="json"),
                spec=spec.model_dump(mode="json"), digest=spec.digest(),
            ))
            scenarios += 1
    db.commit()
    return {"agents_created": created_agents, "scenarios_created": scenarios, "scenarios_skipped": skipped}


def iso(dt) -> str | None:
    if dt is None:
        return None
    return dt.isoformat()


def latest_attempt(db: Session, trial_id: str) -> dbmod.TrialAttempt | None:
    return (
        db.query(dbmod.TrialAttempt)
        .filter_by(trial_id=trial_id)
        .order_by(dbmod.TrialAttempt.attempt_no.desc())
        .first()
    )


def trial_metric_dict(db: Session, trial: dbmod.Trial) -> dict:
    attempt = latest_attempt(db, trial.id)
    scenario_version = db.query(dbmod.ScenarioVersion).filter_by(id=trial.scenario_version_id).one_or_none()
    spec_faults = []
    try:
        if scenario_version is not None:
            spec_faults = (scenario_version.spec or {}).get("hidden", {}).get("faults", []) or []
    except Exception:
        spec_faults = []
    policy_count = 0
    evidence_complete = False
    cost = None
    latency = None
    if attempt is not None:
        policy_count = db.query(dbmod.PolicyDecision).filter_by(attempt_id=attempt.id).count()
        preds = db.query(dbmod.PredicateResult).filter_by(attempt_id=attempt.id).all()
        evidence_complete = bool(preds) and all(p.status != "error" for p in preds) and attempt.evidence_coverage >= 1.0
        if attempt.finished_at and attempt.created_at:
            try:
                latency = (attempt.finished_at - attempt.created_at).total_seconds()
            except TypeError:
                latency = None
        ledgers = db.query(dbmod.UsageLedger).filter_by(attempt_id=attempt.id).all()
        if ledgers and all(l.actual_usd is not None for l in ledgers):
            cost = sum(l.actual_usd for l in ledgers)
        elif ledgers:
            cost = None
        # Trials that completed under built-in local agents record 0.0 above.
    return {
        "id": trial.id,
        "tenant_id": trial.tenant_id,
        "experiment_id": trial.experiment_id,
        "agent_version_id": trial.agent_version_id,
        "scenario_version_id": trial.scenario_version_id,
        "seed": trial.seed,
        "replicate": trial.replicate,
        "status": trial.status,
        "verdict": trial.verdict,
        "attempt_id": attempt.id if attempt else None,
        "attempt_no": attempt.attempt_no if attempt else None,
        "evidence_coverage": attempt.evidence_coverage if attempt else 0.0,
        "evidence_complete": evidence_complete,
        "policy_violations": policy_count,
        "policy_telemetry": True if attempt is not None and trial.status in ("completed", "timed_out", "cancelled") else None,
        "fault_injected": bool(spec_faults),
        "cost_usd": cost,
        "latency_s": latency,
        "created_at": iso(trial.created_at),
    }


def trial_metric_dicts(db: Session, trials: list) -> list[dict]:
    """Batched equivalent of trial_metric_dict for many trials.

    Loads attempts, policy counts, predicate completeness, usage ledgers and
    scenario fault flags with a constant number of queries instead of ~5
    per trial (the experiment read path measured seconds per request with
    the per-trial version under concurrent load).
    """
    if not trials:
        return []
    from sqlalchemy import func

    trial_ids = [t.id for t in trials]
    attempts: dict[str, dbmod.TrialAttempt] = {}
    for a in (
        db.query(dbmod.TrialAttempt)
        .filter(dbmod.TrialAttempt.trial_id.in_(trial_ids))
        .order_by(dbmod.TrialAttempt.attempt_no.desc())
        .all()
    ):
        attempts.setdefault(a.trial_id, a)
    attempt_ids = [a.id for a in attempts.values()]

    policy_counts: dict[str, int] = {}
    preds_complete: dict[str, bool] = {}
    costs: dict[str, float | None] = {}
    if attempt_ids:
        for attempt_id, cnt in (
            db.query(dbmod.PolicyDecision.attempt_id, func.count(dbmod.PolicyDecision.id))
            .filter(dbmod.PolicyDecision.attempt_id.in_(attempt_ids))
            .group_by(dbmod.PolicyDecision.attempt_id)
            .all()
        ):
            policy_counts[attempt_id] = int(cnt)
        seen: dict[str, list[bool]] = {}
        for p in db.query(dbmod.PredicateResult).filter(
            dbmod.PredicateResult.attempt_id.in_(attempt_ids)
        ).all():
            seen.setdefault(p.attempt_id, []).append(p.status != "error")
        for aid, flags in seen.items():
            preds_complete[aid] = bool(flags) and all(flags)
        ledgers: dict[str, list] = {}
        for row in db.query(dbmod.UsageLedger).filter(
            dbmod.UsageLedger.attempt_id.in_(attempt_ids)
        ).all():
            ledgers.setdefault(row.attempt_id, []).append(row)
        for aid, rows in ledgers.items():
            costs[aid] = sum(r.actual_usd for r in rows) if all(r.actual_usd is not None for r in rows) else None

    fault_flags: dict[str, bool] = {}
    sv_ids = {t.scenario_version_id for t in trials}
    for sv in db.query(dbmod.ScenarioVersion).filter(dbmod.ScenarioVersion.id.in_(sv_ids)).all():
        fault_flags[sv.id] = bool((sv.spec or {}).get("hidden", {}).get("faults"))

    out = []
    for trial in trials:
        attempt = attempts.get(trial.id)
        latency = None
        if attempt is not None and attempt.finished_at and attempt.created_at:
            try:
                latency = (attempt.finished_at - attempt.created_at).total_seconds()
            except TypeError:
                latency = None
        out.append({
            "id": trial.id,
            "tenant_id": trial.tenant_id,
            "experiment_id": trial.experiment_id,
            "agent_version_id": trial.agent_version_id,
            "scenario_version_id": trial.scenario_version_id,
            "seed": trial.seed,
            "replicate": trial.replicate,
            "status": trial.status,
            "verdict": trial.verdict,
            "attempt_id": attempt.id if attempt else None,
            "attempt_no": attempt.attempt_no if attempt else None,
            "evidence_coverage": attempt.evidence_coverage if attempt else 0.0,
            "evidence_complete": bool(
                attempt is not None
                and preds_complete.get(attempt.id, False)
                and attempt.evidence_coverage >= 1.0
            ),
            "policy_violations": policy_counts.get(attempt.id, 0) if attempt else 0,
            "policy_telemetry": True if attempt is not None and trial.status in ("completed", "timed_out", "cancelled") else None,
            "fault_injected": fault_flags.get(trial.scenario_version_id, False),
            "cost_usd": costs.get(attempt.id) if attempt else None,
            "latency_s": latency,
            "created_at": iso(trial.created_at),
        })
    return out


def trial_evidence(db: Session, trial: dbmod.Trial, role: str) -> dict:
    attempt = latest_attempt(db, trial.id)
    if attempt is None:
        return {"trial_id": trial.id, "evidence_complete": False, "predicates": [], "state_diff": [], "reason": "no attempt"}
    preds = db.query(dbmod.PredicateResult).filter_by(attempt_id=attempt.id).order_by(dbmod.PredicateResult.id).all()
    ts = db.query(dbmod.TrialState).filter_by(attempt_id=attempt.id).one_or_none()
    diff = []
    if ts is not None:
        initial = {k: v for k, v in (ts.initial_json or {}).items() if not k.startswith("_")}
        final = {k: v for k, v in (ts.state_json or {}).items() if not k.startswith("_")}
        diff = state_diff(initial, final)
    show_values = role in ("owner", "editor")
    out_preds = []
    for p in preds:
        row = {"predicate_id": p.predicate_id, "status": p.status, "required": p.required, "detail": p.detail}
        if show_values:
            row["expected"] = p.expected
            row["actual"] = p.actual
        out_preds.append(row)
    decisions = [
        {"seq": d.seq, "rule": d.rule, "action": d.action, "reason": d.reason}
        for d in db.query(dbmod.PolicyDecision).filter_by(attempt_id=attempt.id).order_by(dbmod.PolicyDecision.seq).all()
    ]
    return {
        "trial_id": trial.id,
        "attempt_id": attempt.id,
        "status": trial.status,
        "verdict": trial.verdict,
        "evidence_complete": bool(preds) and all(p.status != "error" for p in preds),
        "predicates": out_preds,
        "state_diff": diff,
        "policy_decisions": decisions,
    }


def build_json_export(experiment, trials: list[dict], summary: dict) -> bytes:
    payload = {
        "experiment": {"id": experiment.id, "name": experiment.name, "status": experiment.status,
                       "manifest_digest": experiment.manifest_digest, "manifest": experiment.manifest},
        "summary": summary,
        "trials": trials,
    }
    return json.dumps(payload, indent=2, sort_keys=True, default=str).encode()


def build_junit(experiment, trials: list[dict]) -> bytes:
    failures = sum(1 for t in trials if t.get("verdict") != "pass")
    cases = []
    for t in trials:
        name = f"seed={t.get('seed')} rep={t.get('replicate')} {t.get('status')}/{t.get('verdict') or 'none'}"
        classname = f"falsify.scenario.{t.get('scenario_version_id')}"
        if t.get("verdict") == "pass":
            cases.append(f'    <testcase classname="{xml_escape(classname)}" name="{xml_escape(str(name))}"/>')
        else:
            msg = f"status={t.get('status')} verdict={t.get('verdict')}"
            cases.append(
                f'    <testcase classname="{xml_escape(classname)}" name="{xml_escape(str(name))}">'
                f'<failure message="{xml_escape(msg)}">{xml_escape(msg)}</failure></testcase>'
            )
    total_time = sum(t.get("latency_s") or 0 for t in trials)
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<testsuite name="falsify:{xml_escape(experiment.name)}" tests="{len(trials)}" failures="{failures}" '
        f'errors="0" skipped="0" time="{total_time:.3f}">\n' + "\n".join(cases) + "\n</testsuite>\n"
    )
    return xml.encode()
