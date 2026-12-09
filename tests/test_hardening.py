"""Production hardening: settings guard, auth limits, runtime capability,
runner event fencing, parallel-trial isolation (T08/T09/T10/T13)."""

import time

import pytest
from fastapi.testclient import TestClient
from falsify_api.config import Settings
from falsify_core.engine import init_db, make_engine, make_session_factory
from falsify_worker.runner import ArtifactStore, EmbeddedWorker

from tests.test_smoke_e2e import agent_version_id, refund_spec


def test_production_requires_signing_secret(monkeypatch):
    monkeypatch.setenv("FALSIFY_ENV", "production")
    monkeypatch.delenv("FALSIFY_SIGNING_SECRET", raising=False)
    with pytest.raises(RuntimeError):
        Settings()
    monkeypatch.setenv("FALSIFY_SIGNING_SECRET", "test-secret-for-production-settings")
    s = Settings()
    assert s.is_production and s.secure_cookies


def test_auth_rate_limit(monkeypatch, workdir):
    monkeypatch.setenv("FALSIFY_AUTH_MAX_ATTEMPTS", "3")
    engine = make_engine(f"sqlite:///{(workdir / 'rl.db').as_posix()}")
    init_db(engine)
    factory = make_session_factory(engine)
    settings = Settings()
    settings.embedded_worker = False
    settings.artifact_dir = str(workdir / "artifacts")
    settings.benchmark_dir = str(workdir / "no-benchmarks")
    from falsify_api.app import create_app

    app = create_app(session_factory=factory, settings=settings, start_embedded=False)
    with TestClient(app) as client:
        r = client.post("/v1/auth/signup", json={
            "email": "rl@example.com", "password": "correct-horse-9", "name": "RL"})
        assert r.status_code == 200, r.text
        # signup consumed 1 attempt for this identity; two more failures
        # reach the cap, the next attempt is limited before any DB check.
        for _ in range(2):
            r = client.post("/v1/auth/login", json={"email": "rl@example.com", "password": "wrong-password"})
            assert r.status_code == 401
        r = client.post("/v1/auth/login", json={"email": "rl@example.com", "password": "correct-horse-9"})
        assert r.status_code == 429, r.text


def test_runtime_requires_capability_token(authed):
    h = authed
    c = h["client"]
    r = c.post("/v1/scenarios", json={"spec": refund_spec()}, headers=h["headers"])
    sid = r.json()["scenario_id"]
    svid = c.post(f"/v1/scenarios/{sid}/publish", json={}, headers=h["headers"]).json()["id"]
    ref = agent_version_id(h, "reference-agent")
    exp = c.post("/v1/experiments", json={"name": "rt", "agent_version_ids": [ref],
                                          "scenario_version_ids": [svid], "seeds": [1]},
                 headers=h["headers"]).json()["id"]
    trial_id = c.get(f"/v1/experiments/{exp}/trials", headers=h["headers"]).json()["trials"][0]["id"]
    # No token header at all, and a wrong token, are both rejected before
    # any gateway/tool execution.
    r = c.post(f"/v1/runtime/trials/{trial_id}/tools/orders.get", json={"args": {"order_id": "ord_101"}})
    assert r.status_code == 401, r.text
    r = c.post(f"/v1/runtime/trials/{trial_id}/tools/orders.get",
               json={"args": {"order_id": "ord_101"}}, headers={"X-Trial-Token": "wrong-token"})
    assert r.status_code == 401, r.text


def test_runner_events_are_fenced_and_typed(authed):
    h = authed
    c = h["client"]
    r = c.post("/v1/scenarios", json={"spec": refund_spec()}, headers=h["headers"])
    sid = r.json()["scenario_id"]
    svid = c.post(f"/v1/scenarios/{sid}/publish", json={}, headers=h["headers"]).json()["id"]
    ref = agent_version_id(h, "reference-agent")
    exp = c.post("/v1/experiments", json={"name": "runner", "agent_version_ids": [ref],
                                          "scenario_version_ids": [svid], "seeds": [1]},
                 headers=h["headers"]).json()["id"]
    trial_id = c.get(f"/v1/experiments/{exp}/trials", headers=h["headers"]).json()["trials"][0]["id"]
    claim = c.post("/v1/runner/claim", json={"worker_id": "runner-1"}, headers=h["headers"])
    assert claim.status_code == 200 and claim.json()["claimed"] is True, claim.text
    epoch = claim.json()["epoch"]
    # Missing epoch -> 422.
    r = c.post(f"/v1/runner/trials/{trial_id}/events",
               json={"events": [{"type": "runner_progress", "payload": {}}]}, headers=h["headers"])
    assert r.status_code == 422, r.text
    # Stale epoch -> 409.
    r = c.post(f"/v1/runner/trials/{trial_id}/events",
               json={"epoch": epoch + 99, "events": [{"type": "runner_progress", "payload": {}}]},
               headers=h["headers"])
    assert r.status_code == 409, r.text
    # Forged verifier-sensitive event -> 422.
    r = c.post(f"/v1/runner/trials/{trial_id}/events",
               json={"epoch": epoch, "events": [{"type": "fault_triggered", "payload": {}}]},
               headers=h["headers"])
    assert r.status_code == 422, r.text
    # Honest progress event -> accepted.
    r = c.post(f"/v1/runner/trials/{trial_id}/events",
               json={"epoch": epoch, "events": [{"type": "runner_progress", "payload": {"pct": 10}}]},
               headers=h["headers"])
    assert r.status_code == 200 and r.json()["accepted"] == 1, r.text


def test_api_key_read_scope_cannot_mutate(authed):
    h = authed
    c = h["client"]
    created = c.post("/v1/api-keys", json={"scopes": ["read"]}, headers=h["headers"])
    assert created.status_code == 200, created.text
    assert created.json()["scopes"] == ["read"]
    read_key = created.json()["api_key"]
    r = c.get("/v1/agents", headers={"Authorization": f"Bearer {read_key}"})
    assert r.status_code == 200, r.text
    # Mutations require editor role, which the scope check now also gates.
    r = c.post("/v1/agents", json={"name": "sneaky", "adapter_kind": "reference"},
               headers={"Authorization": f"Bearer {read_key}"})
    assert r.status_code == 403 and r.json()["code"] == "scope_required", r.text
    # Invalid scope sets are rejected at creation.
    r = c.post("/v1/api-keys", json={"scopes": ["admin"]}, headers=h["headers"])
    assert r.status_code == 422, r.text


def test_oversized_body_rejected(authed):
    h = authed
    big = {"name": "x" * 1_100_000, "adapter_kind": "reference"}
    r = h["client"].post("/v1/agents", json=big, headers=h["headers"])
    assert r.status_code == 413, r.text


def test_csrf_token_bound_to_session(authed):
    h = authed
    c = h["client"]
    # The client's cookie jar holds the real session + CSRF cookies from
    # signup (cookie auth, no Authorization header).
    real_csrf = next(
        (ck.value for ck in c.cookies.jar if ck.name == "falsify_csrf"), None,
    )
    assert real_csrf, "login must set the CSRF cookie"
    # A self-consistent attacker-invented cookie/header pair is rejected:
    # the header must hash to the value stored on the session row.
    c.cookies.set("falsify_csrf", "attacker-invented-value")
    r = c.post("/v1/agents", json={"name": "csrf-probe", "adapter_kind": "reference"},
               headers={"X-CSRF-Token": "attacker-invented-value"})
    assert r.status_code == 403 and r.json()["code"] == "csrf_failed", r.text
    # The server-issued token still works.
    c.cookies.set("falsify_csrf", real_csrf)
    r = c.post("/v1/agents", json={"name": "csrf-legit", "adapter_kind": "reference"},
               headers={"X-CSRF-Token": real_csrf})
    assert r.status_code == 200, r.text


def test_viewer_cannot_claim_runner_jobs(authed):
    h = authed
    c = h["client"]
    # Second user signs up (own tenant), then owner adds them as viewer.
    other = TestClient(h["app"])
    r = other.post("/v1/auth/signup", json={
        "email": "viewer-claims@example.com", "password": "viewer-pass-99", "name": "V"})
    assert r.status_code == 200, r.text
    viewer_csrf = r.json()["csrf_token"]
    r = c.post(f"/v1/tenants/{h['tenant_id']}/members",
               json={"email": "viewer-claims@example.com", "role": "viewer"}, headers=h["headers"])
    assert r.status_code in (200, 201), r.text
    r = other.post("/v1/runner/claim", json={"worker_id": "viewer-worker"},
                   headers={"X-Tenant-Id": h["tenant_id"], "X-CSRF-Token": viewer_csrf})
    assert r.status_code == 403, r.text


def test_four_parallel_trials_isolated(authed):
    h = authed
    c = h["client"]
    r = c.post("/v1/scenarios", json={"spec": refund_spec()}, headers=h["headers"])
    sid = r.json()["scenario_id"]
    svid = c.post(f"/v1/scenarios/{sid}/publish", json={}, headers=h["headers"]).json()["id"]
    ref = agent_version_id(h, "reference-agent")
    exp = c.post("/v1/experiments", json={"name": "parallel", "agent_version_ids": [ref],
                                          "scenario_version_ids": [svid], "seeds": [1, 2, 3, 4]},
                 headers=h["headers"]).json()["id"]
    store = ArtifactStore(h["settings"].artifact_dir)
    worker = EmbeddedWorker(h["factory"], store, worker_id="parallel-test", concurrency=4)
    worker.start()
    try:
        deadline = time.time() + 90
        trials = []
        while time.time() < deadline:
            trials = c.get(f"/v1/experiments/{exp}/trials?limit=100", headers=h["headers"]).json()["trials"]
            if trials and all(t["status"] in ("completed", "infra_error", "timed_out", "cancelled") for t in trials):
                break
            time.sleep(0.25)
    finally:
        worker.stop()
    assert len(trials) == 4, trials
    assert all(t["verdict"] == "pass" for t in trials), trials
    namespaces = {t["attempt_id"] for t in trials}
    assert len(namespaces) == 4
