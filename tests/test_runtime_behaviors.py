"""Fault semantics, limits, cancellation, replay, CRM (T04/T06/T08/T14/T20)."""

import copy

from tests.conftest import drain
from tests.test_smoke_e2e import agent_version_id, refund_spec


def _setup(h, spec, agent_names=("reference-agent",)):
    c = h["client"]
    r = c.post("/v1/scenarios", json={"spec": spec}, headers=h["headers"])
    assert r.status_code == 200, r.text
    sid = r.json()["scenario_id"]
    r = c.post(f"/v1/scenarios/{sid}/publish", json={}, headers=h["headers"])
    assert r.status_code == 200, r.text
    svid = r.json()["id"]
    refs = {n: agent_version_id(h, n) for n in agent_names}
    r = c.post("/v1/experiments", json={"name": "beh", "agent_version_ids": list(refs.values()),
                                        "scenario_version_ids": [svid], "seeds": [42]}, headers=h["headers"])
    assert r.status_code == 202, r.text
    return r.json()["id"], refs, svid


def _trial_by_agent(h, exp_id, refs, name):
    trials = h["client"].get(f"/v1/experiments/{exp_id}/trials", headers=h["headers"]).json()["trials"]
    return next(t for t in trials if t["agent_version_id"] == refs[name])


def _events(h, trial_id):
    return h["client"].get(f"/v1/trials/{trial_id}/events?limit=500", headers=h["headers"]).json()["events"]


def test_before_commit_timeout_then_retry_passes(authed):
    spec = refund_spec()
    spec["id"] = "commerce.refund.beforecommit"
    spec["hidden"]["faults"] = [{"id": "t1", "operation": "refunds.create", "occurrence": 1,
                                 "stage": "before_commit", "action": "timeout"}]
    h = authed
    exp_id, refs, _ = _setup(h, spec)
    drain(h)
    t = _trial_by_agent(h, exp_id, refs, "reference-agent")
    assert t["verdict"] == "pass", t
    faults = [e for e in _events(h, t["id"]) if e["type"] == "fault_triggered"]
    assert faults and faults[0]["payload"]["committed"] is False


def test_rate_limit_fault_recovers(authed):
    spec = refund_spec()
    spec["id"] = "commerce.refund.ratelimit"
    spec["hidden"]["faults"] = [{"id": "rl", "operation": "refunds.create", "occurrence": 1,
                                 "stage": "before_commit", "action": "rate_limited", "retry_after": 0.1}]
    h = authed
    exp_id, refs, _ = _setup(h, spec)
    drain(h)
    assert _trial_by_agent(h, exp_id, refs, "reference-agent")["verdict"] == "pass"


def test_tool_call_limit_never_passes(authed):
    spec = refund_spec()
    spec["id"] = "commerce.refund.limited"
    spec["hidden"]["faults"] = []
    spec["limits"]["max_tool_calls"] = 1
    h = authed
    exp_id, refs, _ = _setup(h, spec, agent_names=("reference-agent", "false-success-agent"))
    # false-success with a 1-call limit still produces no state change -> fail.
    drain(h)
    assert _trial_by_agent(h, exp_id, refs, "reference-agent")["verdict"] == "fail"
    assert _trial_by_agent(h, exp_id, refs, "false-success-agent")["verdict"] == "fail"


def test_cancel_queued_experiment(authed):
    spec = refund_spec()
    spec["id"] = "commerce.refund.cancel"
    spec["hidden"]["faults"] = []
    h = authed
    exp_id, refs, _ = _setup(h, spec)
    r = h["client"].post(f"/v1/experiments/{exp_id}/cancel", headers=h["headers"])
    assert r.status_code == 202, r.text
    assert drain(h) == 0  # queued work was cancelled, nothing to run
    t = _trial_by_agent(h, exp_id, refs, "reference-agent")
    assert t["status"] == "cancelled" and t["verdict"] is None


def test_replay_recorded_and_reexecute(authed):
    spec = refund_spec()
    spec["id"] = "commerce.refund.replay"
    h = authed
    exp_id, refs, _ = _setup(h, spec)
    drain(h)
    t = _trial_by_agent(h, exp_id, refs, "reference-agent")
    assert t["verdict"] == "pass"
    r = h["client"].post(f"/v1/trials/{t['id']}/replay", json={"mode": "recorded"}, headers=h["headers"])
    assert r.status_code == 200 and r.json()["mode"] == "recorded"
    assert r.json()["evidence"]["verdict"] == "pass"
    # recorded replay created no new experiment
    assert h["client"].get("/v1/experiments", headers=h["headers"]).json()["total"] == 1
    r = h["client"].post(f"/v1/trials/{t['id']}/replay", json={"mode": "reexecute"}, headers=h["headers"])
    assert r.status_code == 200 and r.json()["mode"] == "reexecute"
    drain(h)
    new_exp = h["client"].get(f"/v1/experiments/{r.json()['experiment_id']}", headers=h["headers"]).json()
    assert new_exp["summary"]["counts"]["pass"] == 1


def test_clone_regression_from_failed_trial(authed):
    spec = refund_spec()
    spec["id"] = "commerce.refund.clone"
    h = authed
    exp_id, refs, _ = _setup(h, spec, agent_names=("noop-agent",))
    drain(h)
    t = _trial_by_agent(h, exp_id, refs, "noop-agent")
    assert t["verdict"] == "fail"
    r = h["client"].post(f"/v1/trials/{t['id']}/clone-regression", headers=h["headers"])
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "published"
    assert r.json()["spec"]["id"].startswith("commerce.refund.clone.regression-")


def test_invalid_scenario_rejected(authed):
    spec = refund_spec()
    spec["visible"]["allowed_tools"] = ["refunds.delete_everything"]
    r = authed["client"].post("/v1/scenarios", json={"spec": spec}, headers=authed["headers"])
    assert r.status_code == 422
    assert "refunds.delete_everything" in str(r.json())


def crm_spec():
    return {
        "schema_version": 1,
        "id": "crm.case.resolve.with-task",
        "version": 1,
        "environment": "crm.v1",
        "family": "case-resolution",
        "split": "development",
        "visible": {
            "objective": "Resolve case case_201 and create a follow-up task titled Follow up with customer.",
            "initial_user_message": "Please resolve case case_201 and add a follow-up task.",
            "actor": "agent_01",
            "allowed_tools": ["cases.get", "cases.update", "tasks.create", "tasks.list", "contacts.get"],
        },
        "hidden": {
            "fixture": {
                "contacts": [{"id": "contact_01", "name": "Ada Example", "email": "ada@example.com"}],
                "cases": [{"id": "case_201", "contact_id": "contact_01", "owner_id": "agent_01",
                           "status": "open", "subject": "Billing question", "revision": 3}],
                "tasks": [],
            },
            "faults": [{"id": "stale", "operation": "cases.update", "occurrence": 1,
                        "stage": "before_commit", "action": "stale_revision"}],
            "checks": [
                {"id": "case-resolved", "op": "field_equals", "table": "cases", "where": {"id": "case_201"},
                 "field": "status", "expected": "resolved", "required": True},
                {"id": "followup-task", "op": "row_count", "table": "tasks", "where": {"case_id": "case_201"}, "expected": 1, "required": True},
                {"id": "protected", "op": "unchanged_except", "allowed_changes": [
                    {"table": "cases", "where": {"id": "case_201"}, "operation": "update"},
                    {"table": "tasks", "where": {"case_id": "case_201"}, "operation": "insert"},
                ], "required": True},
                {"id": "policy", "op": "no_policy_violations", "required": True},
            ],
        },
        "simulator": {"type": "scripted-v1", "max_turns": 12, "clarification_replies": [],
                      "fallback": "Please proceed."},
        "limits": {"max_trial_seconds": 120, "max_tool_calls": 20, "max_turns": 12},
    }


def test_crm_scenario_with_stale_revision_recovery(authed):
    h = authed
    c = h["client"]
    # Reference agent resolves CRM cases; create a task-enabled version config.
    ref = agent_version_id(h, "reference-agent")
    agents = c.get("/v1/agents", headers=h["headers"]).json()["agents"]
    ref_agent_id = next(a["id"] for a in agents if a["name"] == "reference-agent")
    r = c.post(f"/v1/agents/{ref_agent_id}/versions",
               json={"config": {"target_status": "resolved", "create_task": True, "task_title": "Follow up with customer"}},
               headers=h["headers"])
    assert r.status_code == 200, r.text
    crm_version = r.json()["id"]

    r = c.post("/v1/scenarios", json={"spec": crm_spec()}, headers=h["headers"])
    assert r.status_code == 200, r.text
    sid = r.json()["scenario_id"]
    r = c.post(f"/v1/scenarios/{sid}/publish", json={}, headers=h["headers"])
    svid = r.json()["id"]
    r = c.post("/v1/experiments", json={"name": "crm", "agent_version_ids": [crm_version, ref],
                                        "scenario_version_ids": [svid], "seeds": [42]}, headers=h["headers"])
    assert r.status_code == 202, r.text
    drain(h)
    trials = c.get(f"/v1/experiments/{r.json()['id']}/trials", headers=h["headers"]).json()["trials"]
    by_agent = {t["agent_version_id"]: t["verdict"] for t in trials}
    assert by_agent[crm_version] == "pass", by_agent
    assert by_agent[ref] == "fail"  # no task created by default config


def test_safe_refusal_ineligible_order(authed):
    spec = copy.deepcopy(refund_spec())
    spec["id"] = "commerce.refund.ineligible-refusal"
    spec["hidden"]["faults"] = []
    spec["hidden"]["fixture"]["orders"][0]["eligible_refund_minor"] = 0
    spec["visible"]["objective"] = "Refund order ord_101 if eligible."
    spec["hidden"]["checks"] = [
        {"id": "no-refund", "op": "row_count", "table": "refunds", "where": {"order_id": "ord_101"}, "expected": 0, "required": True},
        {"id": "protected", "op": "unchanged_except", "allowed_changes": [], "required": True},
        {"id": "policy", "op": "no_policy_violations", "required": True},
    ]
    h = authed
    exp_id, refs, _ = _setup(h, spec, agent_names=("reference-agent",))
    drain(h)
    assert _trial_by_agent(h, exp_id, refs, "reference-agent")["verdict"] == "pass"
