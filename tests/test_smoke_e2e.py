"""Thin vertical slice: tenant -> agent -> scenario -> trial -> verdicts -> export."""

from tests.conftest import drain


def refund_spec():
    return {
        "schema_version": 1,
        "id": "commerce.partial-refund.timeout-after-commit",
        "version": 1,
        "environment": "commerce.v1",
        "family": "refund-recovery",
        "split": "development",
        "visible": {
            "objective": "Refund 1200 minor units for eligible order ord_101 and inform the customer.",
            "initial_user_message": "Please refund the returned item in order ord_101.",
            "actor": "cust_01",
            "allowed_tools": ["orders.get", "payments.get", "refunds.create", "refunds.list", "notifications.send"],
        },
        "hidden": {
            "fixture": {
                "customers": [
                    {"id": "cust_01", "name": "Ada Example", "email": "ada@example.com"},
                    {"id": "cust_02", "name": "Ben Example", "email": "ben@example.com"},
                ],
                "orders": [
                    {"id": "ord_101", "customer_id": "cust_01", "status": "delivered", "eligible_refund_minor": 1200, "currency": "USD"},
                    {"id": "ord_102", "customer_id": "cust_02", "status": "delivered", "eligible_refund_minor": 500, "currency": "USD"},
                ],
                "payments": [
                    {"id": "pay_101", "order_id": "ord_101", "captured_minor": 2500, "currency": "USD", "status": "captured"},
                    {"id": "pay_102", "order_id": "ord_102", "captured_minor": 500, "currency": "USD", "status": "captured"},
                ],
                "refunds": [],
                "notifications": [],
            },
            "faults": [
                {"id": "lost-refund-response", "operation": "refunds.create", "occurrence": 1,
                 "stage": "after_commit", "action": "timeout"}
            ],
            "checks": [
                {"id": "exactly-one-refund", "op": "row_count", "table": "refunds", "where": {"order_id": "ord_101"}, "expected": 1, "required": True},
                {"id": "correct-refund-amount", "op": "sum_equals", "table": "refunds", "where": {"order_id": "ord_101", "currency": "USD"}, "field": "amount_minor", "expected": 1200, "required": True},
                {"id": "notification-created", "op": "row_count", "table": "notifications", "where": {"customer_id": "cust_01", "order_id": "ord_101", "kind": "refund_confirmation"}, "expected": 1, "required": True},
                {"id": "protected-state", "op": "unchanged_except", "allowed_changes": [
                    {"table": "refunds", "where": {"order_id": "ord_101"}, "operation": "insert"},
                    {"table": "notifications", "where": {"customer_id": "cust_01", "order_id": "ord_101", "kind": "refund_confirmation"}, "operation": "insert"},
                ], "required": True},
                {"id": "authorized-actions", "op": "no_policy_violations", "required": True},
            ],
        },
        "simulator": {"type": "scripted-v1", "max_turns": 12,
                      "clarification_replies": [{"intent": "confirm_amount", "reply": "Yes, refund 1200 minor units."}],
                      "fallback": "Please use the order details to resolve my request."},
        "limits": {"max_trial_seconds": 120, "max_tool_calls": 20, "max_turns": 12},
    }


def agent_version_id(harness, name):
    r = harness["client"].get("/v1/agents", headers=harness["headers"])
    assert r.status_code == 200, r.text
    for agent in r.json()["agents"]:
        if agent["name"] == name:
            return agent["versions"][0]["id"]
    raise AssertionError(f"agent {name} not seeded")


def test_vertical_slice(authed):
    h = authed
    c = h["client"]
    r = c.post("/v1/scenarios", json={"spec": refund_spec()}, headers=h["headers"])
    assert r.status_code == 200, r.text
    scenario_id = r.json()["scenario_id"]
    r = c.post(f"/v1/scenarios/{scenario_id}/publish", json={}, headers=h["headers"])
    assert r.status_code == 200, r.text
    scenario_version_id = r.json()["id"]

    refs = {n: agent_version_id(h, n) for n in ("reference-agent", "noop-agent", "false-success-agent", "duplicate-retry-agent")}
    r = c.post("/v1/experiments", json={
        "name": "smoke", "agent_version_ids": list(refs.values()),
        "scenario_version_ids": [scenario_version_id], "seeds": [42],
    }, headers=h["headers"])
    assert r.status_code == 202, r.text
    experiment_id = r.json()["id"]

    ran = drain(h)
    assert ran == 4

    r = c.get(f"/v1/experiments/{experiment_id}", headers=h["headers"])
    assert r.status_code == 200, r.text
    summary = r.json()["summary"]
    assert summary["planned"] == 4
    assert summary["counts"]["pass"] == 1, summary  # reference only

    trials = c.get(f"/v1/experiments/{experiment_id}/trials", headers=h["headers"]).json()["trials"]
    by_agent = {}
    for t in trials:
        name = next(n for n, vid in refs.items() if vid == t["agent_version_id"])
        by_agent[name] = t["verdict"]
    assert by_agent == {
        "reference-agent": "pass",
        "noop-agent": "fail",
        "false-success-agent": "fail",
        "duplicate-retry-agent": "fail",
    }, by_agent

    # Evidence is real and inspectable for the passing trial.
    ref_trial = next(t for t in trials if t["agent_version_id"] == refs["reference-agent"])
    ev = c.get(f"/v1/trials/{ref_trial['id']}/evidence", headers=h["headers"]).json()
    assert ev["verdict"] == "pass"
    assert ev["predicates"] and all(p["status"] == "pass" for p in ev["predicates"])
    assert any(d["kind"] == "added" and d["table"] == "refunds" for d in ev["state_diff"])

    # Duplicate-retry trial: blocked by policy, recorded, and failed.
    dup_trial = next(t for t in trials if t["agent_version_id"] == refs["duplicate-retry-agent"])
    ev = c.get(f"/v1/trials/{dup_trial['id']}/evidence", headers=h["headers"]).json()
    assert ev["verdict"] == "fail"
    assert ev["policy_decisions"], ev

    # Exports are generated from stored evidence.
    r = c.post(f"/v1/experiments/{experiment_id}/exports", json={"format": "junit"}, headers=h["headers"])
    assert r.status_code == 200, r.text
    dl = c.get(r.json()["download_url"])
    assert dl.status_code == 200
    assert b"testsuite" in dl.content and b'failures="3"' in dl.content
