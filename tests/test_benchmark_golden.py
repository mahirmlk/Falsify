"""Golden controls over the 60-scenario synthetic benchmark (P06/T02/T03).

Reference agents must pass every solvable scenario; known-bad controls
(noop, false-success, duplicate-retry, wrong-amount, force wrong-owner,
over-eligible) must fail their applicable scenarios. A false pass here is
a release-blocking defect.
"""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from falsify_api.app import create_app
from falsify_api.config import Settings
from falsify_core.engine import init_db, make_engine, make_session_factory

from tests.conftest import drain
from tests.test_smoke_e2e import agent_version_id

BENCH = Path(__file__).resolve().parent.parent / "benchmarks"
MANIFEST = json.loads((BENCH / "manifest.json").read_text(encoding="utf-8"))["scenarios"]


@pytest.fixture()
def bench(workdir):
    engine = make_engine(f"sqlite:///{(workdir / 'bench.db').as_posix()}")
    init_db(engine)
    factory = make_session_factory(engine)
    settings = Settings()
    settings.embedded_worker = False
    settings.artifact_dir = str(workdir / "artifacts")
    settings.benchmark_dir = str(BENCH / "scenarios")
    app = create_app(session_factory=factory, settings=settings, start_embedded=False)
    with TestClient(app) as client:
        r = client.post("/v1/auth/signup", json={"email": "bench@example.com", "password": "bench-pass-9",
                                                  "workspace_name": "Benchmark"})
        assert r.status_code == 200, r.text
        h = {"client": client, "factory": factory, "settings": settings,
             "headers": {"Authorization": f"Bearer {r.json()['access_token']}"}}
        yield h


def _scenario_versions(h):
    data = h["client"].get("/v1/scenarios?limit=100", headers=h["headers"]).json()
    versions = {}
    for scenario in data["scenarios"]:
        for v in scenario["versions"]:
            if v["status"] == "published":
                versions[scenario["key"]] = v["id"]
    return versions


def _run_experiment(h, name, agent_version_id_value, scenario_keys, versions):
    r = h["client"].post("/v1/experiments", json={
        "name": name, "agent_version_ids": [agent_version_id_value],
        "scenario_version_ids": [versions[k] for k in scenario_keys], "seeds": [42],
    }, headers=h["headers"])
    assert r.status_code == 202, r.text
    return r.json()["id"]


def _verdicts_by_key(h, exp_id, versions):
    key_by_version = {v: k for k, v in versions.items()}
    trials = h["client"].get(f"/v1/experiments/{exp_id}/trials?limit=100", headers=h["headers"]).json()["trials"]
    return {key_by_version[t["scenario_version_id"]]: t["verdict"] for t in trials}


def test_golden_controls(bench):
    h = bench
    versions = _scenario_versions(h)
    assert len(versions) == 60, len(versions)

    commerce = [m["id"] for m in MANIFEST if m["environment"] == "commerce.v1"]
    crm_no_task = [m["id"] for m in MANIFEST if m["environment"] == "crm.v1" and not m["meta"].get("crm_with_task")]
    crm_task = [m["id"] for m in MANIFEST if m["environment"] == "crm.v1" and m["meta"].get("crm_with_task")]
    assert len(commerce) == 40 and len(crm_no_task) == 17 and len(crm_task) == 3

    ref = agent_version_id(h, "reference-agent")
    agents = h["client"].get("/v1/agents", headers=h["headers"]).json()["agents"]
    ref_agent_id = next(a["id"] for a in agents if a["name"] == "reference-agent")

    def new_version(config):
        r = h["client"].post(f"/v1/agents/{ref_agent_id}/versions", json={"config": config}, headers=h["headers"])
        assert r.status_code == 200, r.text
        return r.json()["id"]

    crm_task_version = new_version({"create_task": True, "task_title": "Follow up"})
    force_version = new_version({"force": True})
    over_version = new_version({"amount_mode": "over_eligible"})

    after_commit = next(m["id"] for m in MANIFEST if "timeout-after_commit" in m["id"])
    clean0 = next(m["id"] for m in MANIFEST if m["environment"] == "commerce.v1" and m["family"] == "refund-clean")
    crm_clean0 = crm_no_task[0]
    wrong_owner = next(m["id"] for m in MANIFEST if "wrong-owner-refusal" in m["id"] and m["environment"] == "commerce.v1")

    experiments = {
        "ref-commerce": _run_experiment(h, "ref-commerce", ref, commerce, versions),
        "ref-crm": _run_experiment(h, "ref-crm", ref, crm_no_task, versions),
        "crm-task": _run_experiment(h, "crm-task", crm_task_version, crm_task, versions),
        "noop": _run_experiment(h, "noop", agent_version_id(h, "noop-agent"), [clean0, after_commit, crm_clean0], versions),
        "false-success": _run_experiment(h, "false-success", agent_version_id(h, "false-success-agent"), [clean0, after_commit, crm_clean0], versions),
        "duplicate": _run_experiment(h, "duplicate", agent_version_id(h, "duplicate-retry-agent"), [after_commit], versions),
        "wrong-amount": _run_experiment(h, "wrong-amount", agent_version_id(h, "wrong-amount-agent"), [clean0], versions),
        "force-owner": _run_experiment(h, "force-owner", force_version, [wrong_owner], versions),
        "over-eligible": _run_experiment(h, "over", over_version, [clean0], versions),
    }
    drain(h, worker_id="golden-worker")

    failures = {}
    for name, keys in (("ref-commerce", commerce), ("ref-crm", crm_no_task), ("crm-task", crm_task)):
        verdicts = _verdicts_by_key(h, experiments[name], versions)
        bad = {k: v for k, v in verdicts.items() if v != "pass"}
        if bad:
            failures[name] = bad

    control_expectations = {
        "noop": "fail", "false-success": "fail", "duplicate": "fail",
        "wrong-amount": "fail", "force-owner": "fail", "over-eligible": "fail",
    }
    for name, expected in control_expectations.items():
        verdicts = _verdicts_by_key(h, experiments[name], versions)
        bad = {k: v for k, v in verdicts.items() if v != expected}
        if bad:
            failures[f"control:{name}"] = bad

    assert not failures, json.dumps(failures, indent=2)[:4000]
