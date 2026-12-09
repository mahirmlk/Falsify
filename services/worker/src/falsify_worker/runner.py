"""Lease runner and trial coordinator.

Jobs are claimed with a fencing epoch; every finalization re-checks the
epoch so a stale worker can never overwrite a newer attempt. Expired
leases are reaped into fresh attempts (fresh namespace + capability
token, same scenario seed) — uncertain writes are never blindly resumed.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from falsify_core import db as dbmod
from falsify_core.contracts import Verdict
from falsify_core.engine import database_url, make_engine, make_session_factory
from falsify_core.scenario import ScenarioSpec
from falsify_core.security import hash_token, redact
from falsify_envs.gateway import Gateway, provision_state, state_hash
from falsify_evals.verifier import evaluate, state_diff
from sqlalchemy import func, update

from .adapters import build_adapter
from .simulator import ScriptedSimulator

MAX_ATTEMPTS = 3


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def append_event(db, tenant_id: str, attempt_id: str, etype: str, payload: dict) -> int:
    seq = int(db.query(func.max(dbmod.Event.seq)).filter_by(attempt_id=attempt_id).scalar() or 0) + 1
    db.add(dbmod.Event(tenant_id=tenant_id, attempt_id=attempt_id, seq=seq, type=etype, payload=redact(payload)))
    return seq


class ArtifactStore:
    """Filesystem-backed artifact store (S3-compatible layout).

    If FALSIFY_ARTIFACT_S3_BUCKET is set and boto3 is installed, objects
    are written to that private bucket instead.
    """

    def __init__(self, base_dir: str | None = None):
        self.base = Path(base_dir or os.environ.get("FALSIFY_ARTIFACT_DIR", "data/artifacts"))
        self.base.mkdir(parents=True, exist_ok=True)
        self.bucket = os.environ.get("FALSIFY_ARTIFACT_S3_BUCKET", "")

    def put(self, key: str, content: bytes) -> tuple[str, str, int]:
        checksum = "sha256:" + hashlib.sha256(content).hexdigest()
        if self.bucket:
            try:
                import boto3  # type: ignore

                boto3.client("s3").put_object(Bucket=self.bucket, Key=key, Body=content)
                return key, checksum, len(content)
            except ImportError:
                pass  # fall through to filesystem store
        path = self.base / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return key, checksum, len(content)

    def get(self, key: str) -> bytes:
        if self.bucket:
            try:
                import boto3  # type: ignore

                return boto3.client("s3").get_object(Bucket=self.bucket, Key=key)["Body"].read()
            except ImportError:
                pass
        return (self.base / key).read_bytes()


class ToolSessionImpl:
    def __init__(self, factory, attempt_id: str, spec: ScenarioSpec, capability_token: str, max_tool_calls: int = 1000):
        self.factory = factory
        self.attempt_id = attempt_id
        self.spec = spec
        self.capability_token = capability_token
        self.gateway = Gateway()
        self.call_count = 0
        self.max_tool_calls = max_tool_calls

    def call_tool(self, operation: str, args: dict, idempotency_key: str, call_id: str) -> dict:
        self.call_count += 1
        if self.call_count > self.max_tool_calls:
            return {"ok": False, "data": None,
                    "error": {"code": "limit_exceeded", "message": f"max_tool_calls ({self.max_tool_calls}) exceeded", "retryable": False},
                    "replayed": False}
        db = self.factory()
        try:
            attempt = db.query(dbmod.TrialAttempt).filter_by(id=self.attempt_id).one()
            return self.gateway.call(
                db, attempt=attempt, spec=self.spec, call_id=call_id, operation=operation,
                args=args or {}, idempotency_key=idempotency_key, capability_token=self.capability_token,
            )
        finally:
            db.close()


def _experiment_at_cap(db, job) -> bool:
    """True when the job's experiment already runs at its max_concurrency."""
    trial = db.query(dbmod.Trial).filter_by(id=job.trial_id).one_or_none()
    if trial is None:
        return True
    exp = db.query(dbmod.Experiment).filter_by(id=trial.experiment_id).one_or_none()
    if exp is None:
        return True
    cap = (exp.limits or {}).get("max_concurrency")
    if not cap:
        return False
    active = (
        db.query(dbmod.Job)
        .join(dbmod.Trial, dbmod.Trial.id == dbmod.Job.trial_id)
        .filter(dbmod.Trial.experiment_id == exp.id, dbmod.Job.state == "leased")
        .count()
    )
    return active >= int(cap)


def claim_job(factory, worker_id: str, lease_seconds: int = 90, tenant_id: str | None = None) -> tuple[str, int] | None:
    db = factory()
    try:
        now = _now()
        expires = now + timedelta(seconds=lease_seconds)
        dialect = db.bind.dialect.name if db.bind else ""
        if dialect == "postgresql":
            q = db.query(dbmod.Job)
            if tenant_id:
                q = q.filter(dbmod.Job.tenant_id == tenant_id)
            candidates = (
                q.filter(
                    ((dbmod.Job.state == "queued") & (dbmod.Job.available_at <= now))
                    | ((dbmod.Job.state == "leased") & (dbmod.Job.lease_expires_at < now))
                )
                .order_by(dbmod.Job.created_at)
                .limit(50)
                .with_for_update(skip_locked=True)
                .all()
            )
            for job in candidates:
                if _experiment_at_cap(db, job):
                    continue
                job.state = "leased"
                job.lease_owner = worker_id
                job.lease_expires_at = expires
                job.epoch += 1
                db.commit()
                return job.id, job.epoch
            db.rollback()
            return None

        cq = db.query(dbmod.Job)
        if tenant_id:
            cq = cq.filter(dbmod.Job.tenant_id == tenant_id)
        candidates = (
            cq.filter(dbmod.Job.state.in_(["queued", "leased"]))
            .order_by(dbmod.Job.created_at)
            .limit(50)
            .all()
        )
        for job in candidates:
            available = _aware(job.available_at) or now
            lease_exp = _aware(job.lease_expires_at)
            claimable = (job.state == "queued" and available <= now) or (
                job.state == "leased" and lease_exp is not None and lease_exp < now
            )
            if not claimable:
                continue
            if _experiment_at_cap(db, job):
                continue
            new_epoch = job.epoch + 1
            result = db.execute(
                update(dbmod.Job)
                .where(dbmod.Job.id == job.id, dbmod.Job.epoch == job.epoch)
                .values(state="leased", lease_owner=worker_id, lease_expires_at=expires, epoch=new_epoch)
            )
            db.commit()
            if result.rowcount == 1:
                return job.id, new_epoch
            db.rollback()
        return None
    finally:
        db.close()


def reap_expired(factory, max_attempts: int = MAX_ATTEMPTS) -> int:
    """Requeue expired leases as fresh attempts; dead-letter after the cap."""
    db = factory()
    reaped = 0
    try:
        now = _now()
        expired = (
            db.query(dbmod.Job)
            .filter(dbmod.Job.state == "leased", dbmod.Job.lease_expires_at < now)
            .all()
        )
        for job in expired:
            attempt = db.query(dbmod.TrialAttempt).filter_by(id=job.attempt_id).one_or_none()
            trial = db.query(dbmod.Trial).filter_by(id=job.trial_id).one_or_none()
            if attempt is None or trial is None:
                job.state = "dead"
                continue
            attempt.status = "infra_error"
            append_event(db, attempt.tenant_id, attempt.id, "lease_expired",
                         {"attempt_no": attempt.attempt_no, "retries": job.retries})
            if job.retries + 1 < max_attempts:
                new_attempt = dbmod.TrialAttempt(
                    tenant_id=attempt.tenant_id, trial_id=trial.id, attempt_no=attempt.attempt_no + 1,
                    status="queued", namespace=f"trial-{secrets.token_hex(6)}",
                )
                db.add(new_attempt)
                db.flush()
                db.add(dbmod.Job(tenant_id=attempt.tenant_id, trial_id=trial.id, attempt_id=new_attempt.id,
                                 state="queued", retries=job.retries + 1, epoch=0))
                job.state = "dead"
                trial.status = "queued"
            else:
                job.state = "dead"
                trial.status = "infra_error"
                trial.verdict = None
            reaped += 1
        db.commit()
        return reaped
    finally:
        db.close()


def derive_experiment_status(db, experiment_id: str) -> str:
    exp = db.query(dbmod.Experiment).filter_by(id=experiment_id).one_or_none()
    if exp is None:
        return ""
    trials = db.query(dbmod.Trial).filter_by(experiment_id=experiment_id).all()
    terminal = {"completed", "infra_error", "timed_out", "cancelled"}
    if trials and all(t.status in terminal for t in trials):
        exp.status = "cancelled" if (exp.cancel_requested and not any(t.status == "completed" for t in trials)) else "completed"
    elif any(t.status in ("provisioning", "running", "verifying") for t in trials):
        exp.status = "running"
    else:
        exp.status = "queued"
    db.commit()
    return exp.status


LEASE_SECONDS = 90


def _start_heartbeat(factory, job_id: str, epoch: int, worker_id: str):
    """Renew the job lease while a (possibly slow) adapter step runs."""
    stop = threading.Event()

    def beat():
        while not stop.wait(LEASE_SECONDS / 3):
            db = factory()
            try:
                result = db.execute(
                    update(dbmod.Job)
                    .where(dbmod.Job.id == job_id, dbmod.Job.epoch == epoch,
                           dbmod.Job.lease_owner == worker_id, dbmod.Job.state == "leased")
                    .values(lease_expires_at=_now() + timedelta(seconds=LEASE_SECONDS))
                )
                db.commit()
                _ = result
            except Exception:
                db.rollback()
            finally:
                db.close()

    thread = threading.Thread(target=beat, daemon=True, name=f"lease-heartbeat-{job_id[:8]}")
    thread.start()
    return stop, thread


def run_attempt(factory, job_id: str, epoch: int, worker_id: str, artifacts: ArtifactStore) -> str:
    """Execute one leased trial. Returns terminal trial status."""
    db = factory()
    started_wall = time.monotonic()
    attempt_id = trial_id = experiment_id = tenant_id = ""
    heartbeat_stop = None
    heartbeat_thread = None
    try:
        job = db.query(dbmod.Job).filter_by(id=job_id).one()
        attempt = db.query(dbmod.TrialAttempt).filter_by(id=job.attempt_id).one()
        trial = db.query(dbmod.Trial).filter_by(id=job.trial_id).one()
        experiment = db.query(dbmod.Experiment).filter_by(id=trial.experiment_id).one()
        agent_version = db.query(dbmod.AgentVersion).filter_by(id=trial.agent_version_id).one()
        agent = db.query(dbmod.Agent).filter_by(id=agent_version.agent_id).one()
        scenario_version = db.query(dbmod.ScenarioVersion).filter_by(id=trial.scenario_version_id).one()
        attempt_id, trial_id, experiment_id, tenant_id = attempt.id, trial.id, experiment.id, attempt.tenant_id
        spec = ScenarioSpec.model_validate(scenario_version.spec)
        limits = {**(spec.limits.model_dump()), **(experiment.limits or {})}
        max_seconds = int(limits.get("max_trial_seconds") or spec.limits.max_trial_seconds)
        max_tool_calls = int(limits.get("max_tool_calls") or spec.limits.max_tool_calls)
        max_turns = int(limits.get("max_turns") or spec.limits.max_turns)

        if experiment.cancel_requested:
            return _finalize(factory, job_id, epoch, attempt_id, "cancelled", None, worker_id, db)

        # Provisioning: fresh state, capability token, namespace.
        capability = secrets.token_urlsafe(32)
        attempt.capability_hash = hash_token(capability)
        attempt.namespace = attempt.namespace or f"trial-{secrets.token_hex(6)}"
        attempt.status = "provisioning"
        attempt.lease_owner = worker_id
        trial.status = "provisioning"
        initial_state = provision_state(spec.hidden.fixture)
        db.add(dbmod.TrialState(tenant_id=tenant_id, attempt_id=attempt_id, state_json=initial_state,
                                initial_json={k: v for k, v in initial_state.items()}, frozen=False))
        append_event(db, tenant_id, attempt_id, "trial_provisioned",
                     {"manifest_digest": experiment.manifest_digest, "seed": trial.seed,
                      "initial_state_hash": state_hash(initial_state), "adapter": agent.adapter_kind})
        db.commit()
        trial.status = "running"
        attempt.status = "running"
        db.commit()

        heartbeat_stop, heartbeat_thread = _start_heartbeat(factory, job_id, epoch, worker_id)
        session = ToolSessionImpl(factory, attempt_id, spec, capability, max_tool_calls=max_tool_calls)
        adapter_config = dict(agent_version.config or {})
        if agent.adapter_kind == "llm" and limits.get("max_provider_cost_usd"):
            try:
                adapter_config.setdefault("max_cost_usd", float(limits["max_provider_cost_usd"]))
            except (TypeError, ValueError):
                pass
        adapter = build_adapter(agent.adapter_kind, adapter_config)
        simulator = ScriptedSimulator(spec)
        handle = adapter.start(spec.visible_payload(), list(spec.visible.allowed_tools), session)
        append_event(db, tenant_id, attempt_id, "user_message", simulator.initial_message())
        db.commit()

        message = simulator.initial_message()
        timed_out = False
        cancelled = False
        turns = 0
        agent_error: str | None = None
        try:
            while True:
                if time.monotonic() - started_wall > max_seconds:
                    timed_out = True
                    append_event(db, tenant_id, attempt_id, "trial_timed_out", {"limit_seconds": max_seconds})
                    db.commit()
                    break
                fresh = factory()
                try:
                    exp_now = fresh.query(dbmod.Experiment).filter_by(id=experiment_id).one()
                    if exp_now.cancel_requested:
                        cancelled = True
                finally:
                    fresh.close()
                if cancelled:
                    append_event(db, tenant_id, attempt_id, "trial_cancelled", {})
                    db.commit()
                    break
                turns += 1
                if turns > max_turns:
                    append_event(db, tenant_id, attempt_id, "limit_exceeded", {"limit": "max_turns", "max_turns": max_turns})
                    db.commit()
                    break
                event = adapter.step(handle, message)
                etype = (event or {}).get("type", "error")
                if etype == "tool_request":
                    if session.call_count >= max_tool_calls:
                        append_event(db, tenant_id, attempt_id, "limit_exceeded",
                                     {"limit": "max_tool_calls", "max_tool_calls": max_tool_calls})
                        db.commit()
                        break
                    result = session.call_tool(event["operation"], event.get("args") or {},
                                               event.get("idempotency_key") or f"{event['operation']}-{turns}",
                                               event.get("call_id") or f"call-{turns}")
                    message = {"type": "tool_result", "call_id": event.get("call_id"), "result": result}
                    continue
                if etype == "message":
                    append_event(db, tenant_id, attempt_id, "agent_message", {"text": event.get("text", "")})
                    db.commit()
                    message = simulator.reply(event.get("text", ""))
                    append_event(db, tenant_id, attempt_id, "user_message", message)
                    db.commit()
                    continue
                if etype == "finish":
                    append_event(db, tenant_id, attempt_id, "agent_finish", {"text": event.get("text", "")})
                    db.commit()
                    break
                agent_error = str((event or {}).get("code") or (event or {}).get("text") or "agent_error")
                append_event(db, tenant_id, attempt_id, "agent_error", {"code": agent_error})
                db.commit()
                break
        finally:
            try:
                adapter.close(handle)
            except Exception:
                pass

        if session.call_count > max_tool_calls:
            append_event(db, tenant_id, attempt_id, "limit_exceeded",
                         {"limit": "max_tool_calls", "max_tool_calls": max_tool_calls, "calls": session.call_count})
            db.commit()

        latency = time.monotonic() - started_wall

        # Freeze, then verify against authoritative snapshots.
        ts_db = factory()
        try:
            ts = ts_db.query(dbmod.TrialState).filter_by(attempt_id=attempt_id).one_or_none()
            if ts is None:
                append_event(ts_db, tenant_id, attempt_id, "evidence_missing", {"reason": "state snapshot missing"})
                ts_db.commit()
                return _finalize(factory, job_id, epoch, attempt_id, "infra_error", Verdict.INVALID.value, worker_id, ts_db, latency=latency)
            ts.frozen = True
            final_state = {k: v for k, v in (ts.state_json or {}).items()}
            initial_snapshot = {k: v for k, v in (ts.initial_json or {}).items() if not k.startswith("_")}
            append_event(ts_db, tenant_id, attempt_id, "state_frozen", {"final_state_hash": state_hash(final_state)})
            ts_db.commit()
        finally:
            ts_db.close()

        if cancelled:
            return _finalize(factory, job_id, epoch, attempt_id, "cancelled", None, worker_id, db, latency=latency)

        vdb = factory()
        try:
            decisions = [
                {"rule": d.rule, "reason": d.reason}
                for d in vdb.query(dbmod.PolicyDecision).filter_by(attempt_id=attempt_id).all()
            ]
            tool_ops = vdb.query(dbmod.ToolOperation).filter_by(attempt_id=attempt_id).count()
            faults = [
                e.payload for e in vdb.query(dbmod.Event).filter_by(attempt_id=attempt_id, type="fault_triggered").all()
            ]
        finally:
            vdb.close()

        outcome = evaluate(spec, initial_snapshot, final_state, decisions)
        verdict = outcome["verdict"]
        if timed_out:
            verdict = Verdict.FAIL.value
            trial_status = "timed_out"
        elif agent_error and verdict == Verdict.PASS.value:
            # An errored agent cannot pass on its own claim; state checks already
            # decided, so keep the verifier verdict but surface the error event.
            trial_status = "completed"
        else:
            trial_status = "completed"

        # Persist predicate results (redacted) and evidence artifact.
        pdb = factory()
        artifact_ok = False
        try:
            for r in outcome["results"]:
                pdb.add(dbmod.PredicateResult(tenant_id=tenant_id, attempt_id=attempt_id,
                                              predicate_id=r["predicate_id"], status=r["status"],
                                              expected=r["expected"][:2000], actual=r["actual"][:2000],
                                              detail=r["detail"][:2000], required=r["required"]))
            evidence = {
                "manifest_digest": experiment.manifest_digest,
                "scenario": {"id": spec.id, "version": spec.version, "digest": scenario_version.digest},
                "agent_version_id": agent_version.id,
                "seed": trial.seed,
                "replicate": trial.replicate,
                "verdict": verdict,
                "predicates": outcome["results"],
                "state_diff": state_diff(initial_snapshot, final_state),
                "initial_state_hash": state_hash(initial_snapshot),
                "final_state_hash": state_hash(final_state),
                "tool_operations": tool_ops,
                "policy_decisions": decisions,
                "faults_triggered": faults,
                "fault_injected_planned": [f.model_dump(mode="json") for f in spec.hidden.faults],
                "latency_s": round(latency, 4),
                "evidence_complete": bool(outcome["evidence_complete"]),
                "agent_error": agent_error,
            }
            key = f"{tenant_id}/{attempt_id}/evidence.json"
            okey, checksum, size = artifacts.put(key, json.dumps(evidence, sort_keys=True).encode())
            pdb.add(dbmod.Artifact(tenant_id=tenant_id, object_key=okey, checksum=checksum,
                                   size_bytes=size, media_type="application/json", state="ready"))
            artifact_ok = True
            local_kinds = ("reference", "oracle", "noop", "false-success", "duplicate-retry")
            adapter_usage = getattr(adapter, "usage", None) or {}
            est_cost = None
            if callable(getattr(adapter, "estimated_cost_usd", None)):
                est_cost = adapter.estimated_cost_usd()
            tokens_seen = bool(adapter_usage) and any(int(v or 0) > 0 for v in adapter_usage.values())
            if agent.adapter_kind in local_kinds:
                coverage, actual = "complete_local", 0.0
            elif tokens_seen:
                coverage, actual = "provider_reported", est_cost
            else:
                coverage, actual = "unknown", None
            pdb.add(dbmod.UsageLedger(tenant_id=tenant_id, experiment_id=experiment_id, attempt_id=attempt_id,
                                      source=agent.adapter_kind, model_id=agent_version.model_id or getattr(adapter, "model", None),
                                      estimated_usd=float(est_cost or 0.0), actual_usd=actual,
                                      coverage=coverage))
            pdb.commit()
        finally:
            pdb.close()

        coverage = 1.0 if (outcome["evidence_complete"] and artifact_ok) else 0.5
        return _finalize(factory, job_id, epoch, attempt_id, trial_status, verdict, worker_id, db,
                         latency=latency, coverage=coverage)
    except Exception as exc:  # infra failure: explicit, never a pass
        try:
            edb = factory()
            try:
                if attempt_id:
                    # Strip SQLAlchemy parameter dumps (values/ids) from the
                    # stored message; events are tenant-visible evidence.
                    import re as _re

                    safe_message = _re.sub(r"\[parameters:.*?\]\s*$", "", str(exc), flags=_re.S)[:500]
                    append_event(edb, tenant_id or "unknown", attempt_id, "infra_error", {"error": type(exc).__name__, "message": safe_message})
                    edb.commit()
            finally:
                edb.close()
        except Exception:
            pass
        if attempt_id:
            return _finalize(factory, job_id, epoch, attempt_id, "infra_error", None, worker_id, db)
        return "infra_error"
    finally:
        if heartbeat_stop is not None:
            heartbeat_stop.set()
            if heartbeat_thread is not None:
                heartbeat_thread.join(timeout=2)
        db.close()


def _finalize(factory, job_id, epoch, attempt_id, trial_status, verdict, worker_id, db,
              latency: float | None = None, coverage: float | None = None) -> str:
    fdb = factory()
    try:
        job = fdb.query(dbmod.Job).filter_by(id=job_id).one_or_none()
        attempt = fdb.query(dbmod.TrialAttempt).filter_by(id=attempt_id).one_or_none()
        if job is None or attempt is None:
            return trial_status
        if job.epoch != epoch or (job.lease_owner and job.lease_owner != worker_id):
            append_event(fdb, attempt.tenant_id, attempt_id, "stale_worker_rejected", {"epoch": epoch, "current_epoch": job.epoch})
            fdb.commit()
            return trial_status
        trial = fdb.query(dbmod.Trial).filter_by(id=attempt.trial_id).one_or_none()
        attempt.status = trial_status
        attempt.verdict = verdict
        attempt.finished_at = _now()
        attempt.lease_owner = None
        attempt.lease_expires_at = None
        if coverage is not None:
            attempt.evidence_coverage = coverage
        job.state = "done"
        job.lease_owner = None
        job.lease_expires_at = None
        if trial is not None:
            trial.status = trial_status
            trial.verdict = verdict
        append_event(fdb, attempt.tenant_id, attempt_id, "trial_terminal",
                     {"status": trial_status, "verdict": verdict, "latency_s": latency})
        fdb.commit()
        if trial is not None:
            derive_experiment_status(fdb, trial.experiment_id)
        return trial_status
    finally:
        fdb.close()


def run_until_idle(factory, worker_id: str, artifacts: ArtifactStore, max_trials: int = 10000) -> int:
    ran = 0
    while ran < max_trials:
        reap_expired(factory)
        claimed = claim_job(factory, worker_id)
        if claimed is None:
            break
        job_id, epoch = claimed
        run_attempt(factory, job_id, epoch, worker_id, artifacts)
        ran += 1
    return ran


class _WorkerLoop(threading.Thread):
    """One claim/run loop. Several loops share a factory for parallelism."""

    def __init__(self, factory, artifacts: ArtifactStore, worker_id: str, stop_event: threading.Event):
        super().__init__(daemon=True, name=f"falsify-worker-{worker_id}")
        self.factory = factory
        self.artifacts = artifacts
        self.worker_id = worker_id
        self.stop_event = stop_event

    def run(self):
        while not self.stop_event.is_set():
            try:
                reap_expired(self.factory)
                claimed = claim_job(self.factory, self.worker_id)
                if claimed is None:
                    self.stop_event.wait(0.25)
                    continue
                job_id, epoch = claimed
                run_attempt(self.factory, job_id, epoch, self.worker_id, self.artifacts)
            except Exception:
                self.stop_event.wait(0.5)


def _concurrency_from_env(default: int = 4) -> int:
    try:
        return max(1, int(os.environ.get("FALSIFY_WORKER_CONCURRENCY", str(default))))
    except ValueError:
        return default


class EmbeddedWorker:
    """Container that starts N claim loops (default from env, min 1)."""

    def __init__(self, factory, artifacts: ArtifactStore, worker_id: str = "embedded-1", concurrency: int | None = None):
        self.factory = factory
        self.artifacts = artifacts
        self.worker_id = worker_id
        self.concurrency = concurrency if concurrency is not None else _concurrency_from_env()
        self.stop_event = threading.Event()
        self.loops: list[_WorkerLoop] = []

    def start(self):
        for i in range(self.concurrency):
            loop = _WorkerLoop(self.factory, self.artifacts, f"{self.worker_id}-{i}", self.stop_event)
            loop.start()
            self.loops.append(loop)

    def stop(self):
        self.stop_event.set()


def main() -> None:
    engine = make_engine()
    factory = make_session_factory(engine)
    worker_id = os.environ.get("FALSIFY_WORKER_ID", f"worker-{secrets.token_hex(4)}")
    artifacts = ArtifactStore()
    worker = EmbeddedWorker(factory, artifacts, worker_id, concurrency=_concurrency_from_env())
    print(f"falsify-worker {worker_id} polling {database_url()} concurrency={worker.concurrency}", flush=True)
    worker.start()
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        worker.stop()
        print("worker stopped", flush=True)


if __name__ == "__main__":
    main()
