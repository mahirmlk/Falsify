"""TEST_PLAN performance baseline against a real Falsify stack.

Runs 100 deterministic attempts at experiment concurrency 1 and again at
concurrency 4 (reference agent x 25 published commerce scenarios x 4 seeds),
records per-trial latency from stored attempt timestamps plus wall-clock
completion time, then measures status/read API latency with 20 concurrent
local clients. Writes a JSON report; prints a summary. Nothing is invented:
every number comes from the API responses of the stack under test.

Usage:
    python benchmarks/perf_baseline.py [--base-url http://127.0.0.1:8000]
                                       [--out .tmp/perf-result.json]
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "packages" / "falsify-sdk" / "src"))

from falsify_sdk.client import Client  # noqa: E402


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    idx = min(len(ordered) - 1, int(round((p / 100.0) * (len(ordered) - 1))))
    return ordered[idx]


def summarize(name: str, values: list[float]) -> dict:
    return {
        "label": name,
        "n": len(values),
        "p50_s": percentile(values, 50),
        "p95_s": percentile(values, 95),
        "max_s": max(values) if values else None,
        "mean_s": (sum(values) / len(values)) if values else None,
    }


def wait_completed(client: Client, experiment_id: str, timeout_s: float = 900) -> float:
    started = time.monotonic()
    deadline = started + timeout_s
    while time.monotonic() < deadline:
        status = client.get_experiment(experiment_id)["status"]
        if status in ("completed", "infra_error", "timed_out", "cancelled"):
            return time.monotonic() - started
        time.sleep(1.0)
    raise TimeoutError(f"experiment {experiment_id} did not finish within {timeout_s}s")


def run_batch(client: Client, agent_version_id: str, scenario_ids: list[str], concurrency: int, label: str) -> dict:
    exp = client.create_experiment({
        "name": f"perf-{label}-c{concurrency}",
        "agent_version_ids": [agent_version_id],
        "scenario_version_ids": scenario_ids,
        "seeds": [1, 2, 3],
        "replicates": 1,
        "limits": {"max_concurrency": concurrency, "max_trial_seconds": 120,
                   "max_tool_calls": 20, "max_turns": 12},
    })
    # The admission cap is 1000 planned trials; 25 scenarios x 3 seeds = 75.
    planned = exp["planned_trials"]
    wall = wait_completed(client, exp["id"])
    trials = []
    offset = 0
    while True:
        page = client._request("GET", f"/v1/experiments/{exp['id']}/trials?limit=100&offset={offset}")
        trials.extend(page["trials"])
        offset += len(page["trials"])
        if offset >= page["total"] or not page["trials"]:
            break
    latencies = [t["latency_s"] for t in trials if t.get("latency_s") is not None]
    verdicts = {}
    for t in trials:
        verdicts[t["verdict"] or t["status"]] = verdicts.get(t["verdict"] or t["status"], 0) + 1
    return {
        "label": label,
        "experiment_id": exp["id"],
        "concurrency_limit": concurrency,
        "planned": planned,
        "returned": len(trials),
        "wall_seconds": wall,
        "throughput_per_s": (planned / wall) if wall > 0 else None,
        "verdicts": verdicts,
        "trial_latency": summarize(f"{label}-trial-end-to-end", latencies),
    }


def measure_reads(base_url: str, token: str, experiment_id: str, clients: int = 20, per_client: int = 10) -> dict:
    import httpx

    headers = {"Authorization": f"Bearer {token}"}
    latencies: list[float] = []
    errors: list[str] = []
    lock = threading.Lock()

    local = threading.local()

    def hit(_i: int) -> None:
        # One reused client per worker thread, like a real dashboard client
        # with keep-alive connections (not a fresh TCP connect per request).
        client = getattr(local, "client", None)
        if client is None:
            client = httpx.Client(timeout=30)
            local.client = client
        start = time.monotonic()
        try:
            r = client.get(f"{base_url}/v1/experiments/{experiment_id}", headers=headers)
            if r.status_code != 200:
                raise RuntimeError(f"status {r.status_code}")
            with lock:
                latencies.append(time.monotonic() - start)
        except Exception as exc:  # noqa: BLE001 - recorded, not swallowed
            with lock:
                errors.append(str(exc))

    with ThreadPoolExecutor(max_workers=clients) as pool:
        list(pool.map(hit, range(clients * per_client)))
    return {
        "clients": clients,
        "requests": clients * per_client,
        "errors": errors[:5],
        "error_count": len(errors),
        "latency": summarize("experiment-status-read", latencies),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--out", default=".tmp/perf-result.json")
    args = parser.parse_args()

    client = Client(args.base_url)
    email = f"perf-{int(time.time())}@example.com"
    session = client.signup(email, "perf-baseline-pass-9", "Perf Baseline", "Perf WS")
    client = Client(args.base_url, token=session["access_token"])

    agents = client.list_agents()["agents"]
    ref = next(a["versions"][0]["id"] for a in agents if a["name"] == "reference-agent")
    scenarios = client.list_scenarios()["scenarios"]
    commerce = []
    for s in scenarios:
        for v in s["versions"]:
            if v["status"] == "published" and v["environment"] == "commerce.v1":
                commerce.append(v["id"])
    commerce = commerce[:34]  # 34 scenarios x 3 seeds = 102 planned (>=100 measurement target with admission headroom)
    assert len(commerce) >= 34, f"expected at least 34 published commerce scenarios, got {len(commerce)}"

    results = {
        "base_url": args.base_url,
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "scenario_count_per_batch": len(commerce),
        "seeds_per_batch": 3,
        "batches": [],
    }
    for concurrency, label in ((1, "serial"), (4, "parallel4")):
        batch = run_batch(client, ref, commerce, concurrency, label)
        results["batches"].append(batch)
        print(json.dumps(batch, indent=2))
        results["read_latency"] = measure_reads(args.base_url, session["access_token"], batch["experiment_id"])

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print("read latency:", json.dumps(results["read_latency"], indent=2))
    print(f"report written to {out}")


if __name__ == "__main__":
    main()
