"""HTTP client with bounded retries for safe/idempotent operations only."""

from __future__ import annotations

import time
import uuid
from typing import Any

import httpx


class FalsifyError(Exception):
    def __init__(self, status: int, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details or {}


TERMINAL = ("completed", "cancelled", "infra_error", "timed_out")


class Client:
    def __init__(self, base_url: str = "http://127.0.0.1:8000", api_key: str = "", token: str = "",
                 tenant_id: str = "", timeout: float = 30.0, max_retries: int = 2):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.token = token
        self.tenant_id = tenant_id
        self.timeout = timeout
        self.max_retries = max_retries

    def _headers(self, idempotency_key: str = "") -> dict:
        headers = {"Content-Type": "application/json"}
        cred = self.api_key or self.token
        if cred:
            headers["Authorization"] = f"Bearer {cred}"
        if self.tenant_id:
            headers["X-Tenant-Id"] = self.tenant_id
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return headers

    def _request(self, method: str, path: str, json_body: dict | None = None, *, idempotent: bool = False) -> Any:
        attempts = (self.max_retries + 1) if idempotent else 1
        last_exc: Exception | None = None
        for attempt in range(attempts):
            try:
                with httpx.Client(timeout=self.timeout, follow_redirects=False) as client:
                    resp = client.request(method, f"{self.base_url}{path}", json=json_body,
                                          headers=self._headers(uuid.uuid4().hex if method == "POST" and idempotent else ""))
                if resp.status_code >= 400:
                    try:
                        body = resp.json()
                    except Exception:
                        body = {"message": resp.text}
                    raise FalsifyError(resp.status_code, body.get("code", "error"), body.get("message", resp.text), body.get("details") or {})
                return resp.json() if resp.content else {}
            except (httpx.ConnectError, httpx.TimeoutException) as exc:
                last_exc = exc
                if attempt + 1 >= attempts:
                    raise FalsifyError(503, "unavailable", f"could not reach Falsify API: {exc}") from exc
                time.sleep(0.25 * (attempt + 1))
        raise FalsifyError(503, "unavailable", str(last_exc))

    # -- auth helpers -------------------------------------------------------
    def signup(self, email: str, password: str, name: str = "", workspace_name: str = "") -> dict:
        return self._request("POST", "/v1/auth/signup", {"email": email, "password": password, "name": name, "workspace_name": workspace_name})

    def login(self, email: str, password: str, tenant_id: str = "") -> dict:
        return self._request("POST", "/v1/auth/login", {"email": email, "password": password, "tenant_id": tenant_id})

    def me(self) -> dict:
        return self._request("GET", "/v1/auth/me", idempotent=True)

    # -- registries ---------------------------------------------------------
    def list_agents(self) -> dict:
        return self._request("GET", "/v1/agents", idempotent=True)

    def create_agent(self, name: str, adapter_kind: str) -> dict:
        return self._request("POST", "/v1/agents", {"name": name, "adapter_kind": adapter_kind}, idempotent=True)

    def create_agent_version(self, agent_id: str, config: dict | None = None, model_id: str | None = None) -> dict:
        return self._request("POST", f"/v1/agents/{agent_id}/versions", {"config": config or {}, "model_id": model_id}, idempotent=True)

    def list_environments(self) -> dict:
        return self._request("GET", "/v1/environments", idempotent=True)

    def list_scenarios(self) -> dict:
        return self._request("GET", "/v1/scenarios?limit=100", idempotent=True)

    def create_scenario(self, spec: dict) -> dict:
        return self._request("POST", "/v1/scenarios", {"spec": spec}, idempotent=True)

    def publish_scenario(self, scenario_id: str, version_no: int | None = None) -> dict:
        return self._request("POST", f"/v1/scenarios/{scenario_id}/publish", {"version_no": version_no}, idempotent=True)

    # -- experiments ----------------------------------------------------------
    def create_experiment(self, payload: dict) -> dict:
        return self._request("POST", "/v1/experiments", payload, idempotent=True)

    def get_experiment(self, experiment_id: str) -> dict:
        return self._request("GET", f"/v1/experiments/{experiment_id}", idempotent=True)

    def list_experiment_trials(self, experiment_id: str) -> dict:
        return self._request("GET", f"/v1/experiments/{experiment_id}/trials?limit=100", idempotent=True)

    def cancel_experiment(self, experiment_id: str) -> dict:
        return self._request("POST", f"/v1/experiments/{experiment_id}/cancel", {}, idempotent=True)

    def wait(self, experiment_id: str, timeout_s: float = 600.0, poll_s: float = 1.0) -> dict:
        deadline = time.monotonic() + timeout_s
        while True:
            exp = self.get_experiment(experiment_id)
            if exp.get("status") in ("completed", "cancelled"):
                return exp
            if time.monotonic() > deadline:
                raise FalsifyError(408, "timeout", f"experiment {experiment_id} did not finish within {timeout_s}s")
            time.sleep(poll_s)

    def get_trial(self, trial_id: str) -> dict:
        return self._request("GET", f"/v1/trials/{trial_id}", idempotent=True)

    def get_trial_events(self, trial_id: str, after: int = 0) -> dict:
        return self._request("GET", f"/v1/trials/{trial_id}/events?after={after}&limit=500", idempotent=True)

    def get_trial_evidence(self, trial_id: str) -> dict:
        return self._request("GET", f"/v1/trials/{trial_id}/evidence", idempotent=True)

    def replay_trial(self, trial_id: str, mode: str = "recorded") -> dict:
        return self._request("POST", f"/v1/trials/{trial_id}/replay", {"mode": mode}, idempotent=True)

    # -- comparison / gates / exports -------------------------------------------
    def compare(self, baseline_experiment_id: str, candidate_experiment_id: str, gate: dict | None = None) -> dict:
        return self._request("POST", "/v1/comparisons",
                             {"baseline_experiment_id": baseline_experiment_id,
                              "candidate_experiment_id": candidate_experiment_id, "gate": gate or {}}, idempotent=True)

    def get_gate(self, comparison_id: str) -> dict:
        return self._request("GET", f"/v1/comparisons/{comparison_id}/gate", idempotent=True)

    def export_experiment(self, experiment_id: str, fmt: str = "json") -> dict:
        return self._request("POST", f"/v1/experiments/{experiment_id}/exports", {"format": fmt}, idempotent=True)

    def download(self, url_path: str) -> bytes:
        with httpx.Client(timeout=self.timeout, follow_redirects=False) as client:
            resp = client.get(f"{self.base_url}{url_path}")
        if resp.status_code >= 400:
            raise FalsifyError(resp.status_code, "download_failed", resp.text[:500])
        return resp.content
