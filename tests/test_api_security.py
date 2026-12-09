"""Tenancy isolation, roles, API keys, idempotency (T10/T13 + API contract)."""

from tests.conftest import drain
from tests.test_smoke_e2e import agent_version_id, refund_spec


def _publish_refund(h):
    c = h["client"]
    r = c.post("/v1/scenarios", json={"spec": refund_spec()}, headers=h["headers"])
    assert r.status_code == 200, r.text
    sid = r.json()["scenario_id"]
    r = c.post(f"/v1/scenarios/{sid}/publish", json={}, headers=h["headers"])
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_cross_tenant_isolation(authed):
    h = authed
    c = h["client"]
    svid = _publish_refund(h)
    ref = agent_version_id(h, "reference-agent")
    r = c.post("/v1/experiments", json={"name": "t1", "agent_version_ids": [ref],
                                        "scenario_version_ids": [svid], "seeds": [1]}, headers=h["headers"])
    exp_id = r.json()["id"]
    drain(h)
    trial_id = c.get(f"/v1/experiments/{exp_id}/trials", headers=h["headers"]).json()["trials"][0]["id"]

    r2 = c.post("/v1/auth/signup", json={"email": "other@example.com", "password": "another-pass-9",
                                         "workspace_name": "Other Co"})
    assert r2.status_code == 200, r2.text
    other = {"Authorization": f"Bearer {r2.json()['access_token']}"}
    for path in (f"/v1/experiments/{exp_id}", f"/v1/trials/{trial_id}", f"/v1/trials/{trial_id}/evidence",
                 f"/v1/trials/{trial_id}/events", f"/v1/experiments/{exp_id}/trials"):
        r = c.get(path, headers=other)
        assert r.status_code == 404, (path, r.status_code, r.text)
    r = c.post(f"/v1/scenarios/{svid}/publish", json={}, headers=other)
    assert r.status_code == 404
    r = c.post("/v1/experiments", json={"name": "x", "agent_version_ids": [ref],
                                        "scenario_version_ids": [svid], "seeds": [1]}, headers=other)
    assert r.status_code == 404


def test_viewer_cannot_mutate_and_sees_no_hidden_checks(authed):
    h = authed
    c = h["client"]
    svid = _publish_refund(h)
    tenant_id = h["auth"]["tenant"]["id"]
    # Register a second user, then add them to tenant 1 as viewer.
    r2 = c.post("/v1/auth/signup", json={"email": "viewer@example.com", "password": "viewer-pass-9"})
    assert r2.status_code == 200
    r = c.post(f"/v1/tenants/{tenant_id}/members", json={"email": "viewer@example.com", "role": "viewer"},
               headers=h["headers"])
    assert r.status_code == 200, r.text
    r = c.post("/v1/auth/login", json={"email": "viewer@example.com", "password": "viewer-pass-9",
                                       "tenant_id": tenant_id})
    assert r.status_code == 200, r.text
    viewer = {"Authorization": f"Bearer {r.json()['access_token']}"}
    r = c.get("/v1/scenarios", headers=viewer)
    assert r.status_code == 200
    serialized = str(r.json())
    assert "exactly-one-refund" not in serialized and "hidden" not in serialized
    ref = agent_version_id(h, "reference-agent")
    r = c.post("/v1/experiments", json={"name": "nope", "agent_version_ids": [ref],
                                        "scenario_version_ids": [svid], "seeds": [1]}, headers=viewer)
    assert r.status_code == 403


def test_api_key_lifecycle(authed):
    h = authed
    c = h["client"]
    r = c.post("/v1/api-keys", headers=h["headers"])
    assert r.status_code == 200, r.text
    key = r.json()["api_key"]
    key_id = r.json()["id"]
    r = c.get("/v1/agents", headers={"Authorization": f"Bearer {key}"})
    assert r.status_code == 200
    r = c.post(f"/v1/api-keys/{key_id}/revoke", headers=h["headers"])
    assert r.status_code == 200
    r = c.get("/v1/agents", headers={"Authorization": f"Bearer {key}"})
    assert r.status_code == 401


def test_experiment_idempotency(authed):
    h = authed
    c = h["client"]
    svid = _publish_refund(h)
    ref = agent_version_id(h, "reference-agent")
    payload = {"name": "idem", "agent_version_ids": [ref], "scenario_version_ids": [svid], "seeds": [7]}
    headers = {**h["headers"], "Idempotency-Key": "exp-key-1"}
    r1 = c.post("/v1/experiments", json=payload, headers=headers)
    r2 = c.post("/v1/experiments", json=payload, headers=headers)
    assert r1.status_code == 202 and r2.status_code == 202
    assert r1.json()["id"] == r2.json()["id"]
    total = c.get("/v1/experiments", headers=h["headers"]).json()["total"]
    assert total == 1
    r3 = c.post("/v1/experiments", json={**payload, "name": "different"}, headers=headers)
    assert r3.status_code == 409


def test_unauthenticated_and_bad_password(authed):
    c = authed["client"]
    c.cookies.clear()  # drop the signup session cookie; header auth is tested below
    assert c.get("/v1/agents").status_code == 401
    r = c.post("/v1/auth/login", json={"email": "owner@example.com", "password": "wrong-password"})
    assert r.status_code == 401
    r = c.get("/v1/agents", headers={"Authorization": "Bearer nonsense"})
    assert r.status_code == 401
