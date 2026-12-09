"""Real-server CLI test + gate logic (T15/T16, EVALS exit codes)."""

import socket
import threading

import pytest
import uvicorn
import yaml
from falsify_evals.comparison import compare, evaluate_gate

from tests.test_smoke_e2e import refund_spec


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture()
def live_server(harness):
    port = _free_port()
    config = uvicorn.Config(harness["app"], host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    import httpx

    for _ in range(100):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/healthz", timeout=1).status_code == 200:
                break
        except Exception:
            threading.Event().wait(0.1)
    yield port
    server.should_exit = True
    thread.join(timeout=5)


def test_gate_logic_unit():
    def trial(sid, seed, verdict, **kw):
        return {"scenario_version_id": sid, "seed": seed, "replicate": 0, "status": "completed",
                "verdict": verdict, "evidence_complete": True, "policy_violations": 0,
                "policy_telemetry": True, "fault_injected": False, "cost_usd": 0.0, "latency_s": 1.0, **kw}

    scenarios = [f"s{i}" for i in range(12)]
    baseline = [trial(s, 42, "pass") for s in scenarios]
    candidate_ok = [trial(s, 42, "pass") for s in scenarios]
    comp = compare(baseline, candidate_ok)
    gate = evaluate_gate(comp, candidate_ok)
    assert gate["verdict"] == "pass" and gate["exit_code"] == 0, gate

    candidate_bad = [trial(s, 42, "fail") for s in scenarios]
    comp2 = compare(baseline, candidate_bad)
    gate2 = evaluate_gate(comp2, candidate_bad)
    assert gate2["verdict"] == "fail" and gate2["exit_code"] == 2, gate2

    few = [trial(s, 42, "pass") for s in scenarios[:3]]
    gate3 = evaluate_gate(compare(few, few), few)
    assert gate3["exit_code"] == 3 and gate3["verdict"] == "insufficient_evidence"


def test_cli_against_real_server(authed, live_server, workdir):
    from falsify_sdk.cli import main as cli_main
    from falsify_sdk.client import Client

    port = live_server
    base = f"http://127.0.0.1:{port}"
    token = authed["auth"]["access_token"]
    client = Client(base, token=token)

    # Prepare one published scenario through the API.
    spec = refund_spec()
    scenario_id = client.create_scenario(spec)["scenario_id"]
    client.publish_scenario(scenario_id)

    # scenarios validate (offline, typed DSL)
    spec_path = workdir / "refund.yaml"
    spec_path.write_text(yaml.safe_dump(spec), encoding="utf-8")
    assert cli_main(["--json", "scenarios", "validate", "--file", str(spec_path)]) == 0

    # agents list via CLI
    assert cli_main(["--base-url", base, "--token", token, "--json", "agents", "list"]) == 0

    # experiment file in the documented shape (names resolved by the CLI)
    exp_path = workdir / "experiment.yaml"
    exp_path.write_text(yaml.safe_dump({
        "schema_version": 1, "name": "cli-run",
        "agent_version_ids": ["reference-agent-v1"],
        "scenario_version_ids": ["commerce.partial-refund.timeout-after-commit-v1"],
        "seeds": [42], "simulator": "scripted-v1",
        "limits": {"max_concurrency": 1, "max_trial_seconds": 60, "max_tool_calls": 20, "max_turns": 12,
                   "max_provider_cost_usd": "0.00"},
    }), encoding="utf-8")

    # The test server runs with the embedded worker OFF, so drain jobs
    # in-process through the same factory the server uses.
    from tests.conftest import drain

    assert cli_main(["--base-url", base, "--token", token, "--json", "run", "--file", str(exp_path)]) == 0
    drain(authed)
    experiments = client._request("GET", "/v1/experiments")
    exp_id = experiments["experiments"][0]["id"]
    assert cli_main(["--base-url", base, "--token", token, "--json", "status", exp_id]) == 0

    out_path = workdir / "out.xml"
    assert cli_main(["--base-url", base, "--token", token, "export", exp_id,
                     "--format", "junit", "-o", str(out_path)]) == 0
    assert b"testsuite" in out_path.read_bytes()

    # Gate on a single paired scenario must be insufficient evidence (exit 3).
    comp = client.compare(exp_id, exp_id)
    assert comp["gate"]["exit_code"] == 3
    assert cli_main(["--base-url", base, "--token", token, "gate", comp["id"]]) == 3
