"""falsify CLI. JSON to stdout with --json; diagnostics to stderr.

Gate exit codes (docs/EVALS.md): 0 pass, 2 gate fail, 3 insufficient
evidence, 1 client/infrastructure error.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import yaml

from .client import Client, FalsifyError


def _client(args) -> Client:
    return Client(
        base_url=args.base_url or os.environ.get("FALSIFY_BASE_URL", "http://127.0.0.1:8000"),
        api_key=args.api_key or os.environ.get("FALSIFY_API_KEY", ""),
        token=args.token or os.environ.get("FALSIFY_TOKEN", ""),
        tenant_id=args.tenant or os.environ.get("FALSIFY_TENANT_ID", ""),
        timeout=args.timeout,
    )


def _emit(args, payload, human: str | None = None) -> None:
    if args.json or human is None:
        print(json.dumps(payload, indent=2, default=str))
    else:
        print(human)


def _resolve_agent(client: Client, ref: str) -> str:
    if len(ref) == 36 and ref.count("-") == 4:
        return ref
    agents = client.list_agents()["agents"]
    for agent in agents:
        names = {agent["name"], f"{agent['name']}-v1"}
        if ref in names and agent["versions"]:
            return agent["versions"][0]["id"]
    raise FalsifyError(404, "not_found", f"cannot resolve agent reference: {ref}")


def _resolve_scenario(client: Client, ref: str) -> str:
    if len(ref) == 36 and ref.count("-") == 4:
        return ref
    key = ref[:-3] if ref.endswith("-v1") else ref
    for scenario in client.list_scenarios()["scenarios"]:
        if scenario["key"] == key or scenario["key"] == ref:
            published = [v for v in scenario["versions"] if v["status"] == "published"]
            if published:
                return published[-1]["id"]
    raise FalsifyError(404, "not_found", f"cannot resolve scenario reference: {ref}")


def _load_yaml(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise FalsifyError(422, "validation_error", f"{path} must contain a mapping")
    return data


def cmd_agents_register(args) -> int:
    client = _client(args)
    config = json.loads(args.config) if args.config else {}
    agent = client.create_agent(args.name, args.kind)
    version = client.create_agent_version(agent["id"], config, args.model)
    _emit(args, {"agent": agent, "version": version}, f"registered {args.name} ({args.kind}) version {version['id']}")
    return 0


def cmd_agents_list(args) -> int:
    client = _client(args)
    data = client.list_agents()
    _emit(args, data, "\n".join(f"{a['name']} [{a['adapter_kind']}]" for a in data["agents"]) or "(no agents)")
    return 0


def cmd_scenarios_validate(args) -> int:
    from falsify_core.scenario import ScenarioSpec
    from falsify_envs.validation import validate_scenario

    spec = ScenarioSpec.model_validate(_load_yaml(args.file))
    errors = validate_scenario(spec)
    if errors:
        _emit(args, {"valid": False, "errors": errors}, "INVALID:\n- " + "\n- ".join(errors))
        return 2
    _emit(args, {"valid": True, "id": spec.id, "digest": spec.digest()}, f"valid: {spec.id} {spec.digest()}")
    return 0


def cmd_scenarios_list(args) -> int:
    client = _client(args)
    data = client.list_scenarios()
    _emit(args, data, "\n".join(s["key"] for s in data["scenarios"]) or "(no scenarios)")
    return 0


def cmd_run(args) -> int:
    client = _client(args)
    spec = _load_yaml(args.file)
    payload = {
        "name": spec.get("name", "cli-run"),
        "agent_version_ids": [_resolve_agent(client, r) for r in spec.get("agent_version_ids", [])],
        "scenario_version_ids": [_resolve_scenario(client, r) for r in spec.get("scenario_version_ids", [])],
        "seeds": spec.get("seeds", [42]),
        "simulator": spec.get("simulator", "scripted-v1"),
        "limits": spec.get("limits", {}),
    }
    experiment = client.create_experiment(payload)
    _emit(args, experiment, f"experiment {experiment['id']} queued ({experiment['planned_trials']} trials)")
    if args.wait:
        done = client.wait(experiment["id"], timeout_s=args.timeout * 10)
        _emit(args, done["summary"], f"status={done['status']} strict_completion={done['summary'].get('strict_completion')}")
    return 0


def cmd_status(args) -> int:
    client = _client(args)
    exp = client.get_experiment(args.experiment_id)
    _emit(args, exp, f"{exp['name']}: {exp['status']} summary={json.dumps(exp['summary'].get('counts'))}")
    return 0


def cmd_wait(args) -> int:
    client = _client(args)
    exp = client.wait(args.experiment_id, timeout_s=args.timeout * 10)
    _emit(args, exp, f"finished: {exp['status']}")
    return 0


def cmd_compare(args) -> int:
    client = _client(args)
    result = client.compare(args.baseline, args.candidate)
    _emit(args, result, f"comparison {result['id']} gate={result['gate']['verdict']} exit={result['gate']['exit_code']}")
    return result["gate"]["exit_code"] if not args.no_gate_exit else 0


def cmd_gate(args) -> int:
    client = _client(args)
    gate = client.get_gate(args.comparison_id)
    _emit(args, gate, f"gate: {gate['verdict']} (exit {gate['exit_code']})")
    return int(gate["exit_code"])


def cmd_export(args) -> int:
    client = _client(args)
    meta = client.export_experiment(args.experiment_id, args.format)
    content = client.download(meta["download_url"])
    if args.output:
        with open(args.output, "wb") as fh:
            fh.write(content)
        print(f"wrote {args.output} ({len(content)} bytes, {meta['checksum']})", file=sys.stderr)
    else:
        sys.stdout.buffer.write(content)
    return 0


def cmd_cancel(args) -> int:
    client = _client(args)
    result = client.cancel_experiment(args.experiment_id)
    _emit(args, result, f"cancellation requested: {result['status']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="falsify", description="Falsify evaluation CLI")
    p.add_argument("--base-url", default="")
    p.add_argument("--api-key", default="")
    p.add_argument("--token", default="")
    p.add_argument("--tenant", default="")
    p.add_argument("--timeout", type=float, default=30.0)
    p.add_argument("--json", action="store_true", help="emit JSON to stdout")
    sub = p.add_subparsers(dest="command", required=True)

    pa = sub.add_parser("agents")
    psa = pa.add_subparsers(dest="sub", required=True)
    r = psa.add_parser("register")
    r.add_argument("--name", required=True)
    r.add_argument("--kind", default="reference")
    r.add_argument("--config", default="")
    r.add_argument("--model", default=None)
    r.set_defaults(func=cmd_agents_register)
    psa.add_parser("list").set_defaults(func=cmd_agents_list)

    ps = sub.add_parser("scenarios")
    pss = ps.add_subparsers(dest="sub", required=True)
    v = pss.add_parser("validate")
    v.add_argument("--file", required=True)
    v.set_defaults(func=cmd_scenarios_validate)
    pss.add_parser("list").set_defaults(func=cmd_scenarios_list)

    run = sub.add_parser("run")
    run.add_argument("--file", required=True)
    run.add_argument("--wait", action="store_true")
    run.set_defaults(func=cmd_run)

    st = sub.add_parser("status")
    st.add_argument("experiment_id")
    st.set_defaults(func=cmd_status)

    w = sub.add_parser("wait")
    w.add_argument("experiment_id")
    w.set_defaults(func=cmd_wait)

    comp = sub.add_parser("compare")
    comp.add_argument("--baseline", required=True)
    comp.add_argument("--candidate", required=True)
    comp.add_argument("--no-gate-exit", action="store_true")
    comp.set_defaults(func=cmd_compare)

    gate = sub.add_parser("gate")
    gate.add_argument("comparison_id")
    gate.set_defaults(func=cmd_gate)

    ex = sub.add_parser("export")
    ex.add_argument("experiment_id")
    ex.add_argument("--format", choices=["json", "junit"], default="json")
    ex.add_argument("-o", "--output", default="")
    ex.set_defaults(func=cmd_export)

    cx = sub.add_parser("cancel")
    cx.add_argument("experiment_id")
    cx.set_defaults(func=cmd_cancel)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except FalsifyError as exc:
        print(f"error [{exc.code}]: {exc.message}", file=sys.stderr)
        return 1
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # validation errors etc. are client errors, not tracebacks
        print(f"error [{type(exc).__name__}]: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
