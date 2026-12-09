"""Optional provider-backed agent (OpenAI-compatible chat completions).

Disabled unless OPENAI_API_KEY / FALSIFY_PROVIDER_MODEL are configured.
Deterministic demo and CI never call this adapter. Tool calls are issued
only through the trial-scoped session. Provider-reported token usage is
accumulated on the adapter and read back by the coordinator into the usage
ledger; dollar cost is estimated only when the agent version configures
pricing (``price_per_1m_input_usd`` / ``price_per_1m_output_usd``), and an
optional ``max_cost_usd`` cap (injected by the coordinator from the
experiment budget) stops further provider calls once reached.
"""

from __future__ import annotations

import json
import os
from typing import Any

import httpx

from .adapters import validate_public_https


class LlmAdapter:
    name = "llm"

    def __init__(self, config: dict | None = None):
        cfg = config or {}
        self.model = cfg.get("model") or os.environ.get("FALSIFY_PROVIDER_MODEL", "")
        self.api_key = os.environ.get("OPENAI_API_KEY", "")
        self.base_url = cfg.get("base_url") or os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
        if not self.model or not self.api_key:
            raise ValueError("llm adapter requires FALSIFY_PROVIDER_MODEL and OPENAI_API_KEY")
        # Tenant-configured base URLs are SSRF-checked like HTTP adapters.
        # Loopback HTTP (local dev providers) requires an explicit opt-in.
        allow_local = os.environ.get("FALSIFY_ALLOW_LOCAL_PROVIDER", "") in ("1", "true")
        validate_public_https(self.base_url, allow_loopback_http=allow_local)
        self.max_tool_rounds = int(cfg.get("max_tool_rounds", 8))
        self.price_in = float(cfg.get("price_per_1m_input_usd") or 0.0)
        self.price_out = float(cfg.get("price_per_1m_output_usd") or 0.0)
        self.max_cost_usd = float(cfg.get("max_cost_usd") or 0.0) or None
        # Accumulated across every provider call in this trial.
        self.usage: dict[str, int] = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        self.provider_calls = 0

    def estimated_cost_usd(self) -> float | None:
        if not self.price_in and not self.price_out:
            return None
        return (self.usage["prompt_tokens"] / 1_000_000 * self.price_in
                + self.usage["completion_tokens"] / 1_000_000 * self.price_out)

    def start(self, visible_task, tool_manifest, session):
        return {"task": visible_task, "tools": tool_manifest, "session": session, "messages": []}

    def close(self, handle):
        pass

    def cancel(self, handle):
        pass

    def step(self, handle: Any, message: dict) -> dict:
        session = handle["session"]
        task = handle["task"]
        system = (
            "You are a support operations agent. Use only the provided tools to accomplish the objective. "
            'Reply with JSON: {"tool": <name|null>, "args": {...}, "idempotency_key": "...", "text": "..."}'
        )
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps({"visible_task": task, "tools": handle["tools"], "message": message})},
        ]
        for round_no in range(self.max_tool_rounds):
            est = self.estimated_cost_usd()
            if self.max_cost_usd is not None and est is not None and est >= self.max_cost_usd:
                return {"type": "error", "code": "budget_exceeded"}
            with httpx.Client(timeout=60.0, follow_redirects=False) as client:
                resp = client.post(
                    f"{self.base_url.rstrip('/')}/chat/completions",
                    headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                    json={"model": self.model, "messages": messages, "temperature": 0},
                )
                resp.raise_for_status()
                body = resp.json()
            self.provider_calls += 1
            usage = body.get("usage") or {}
            for field in ("prompt_tokens", "completion_tokens", "total_tokens"):
                try:
                    self.usage[field] += int(usage.get(field) or 0)
                except (TypeError, ValueError):
                    pass
            content = body["choices"][0]["message"].get("content") or "{}"
            try:
                parsed = json.loads(content)
            except json.JSONDecodeError:
                return {"type": "finish", "text": content}
            tool = parsed.get("tool")
            if not tool:
                return {"type": "finish", "text": parsed.get("text", content)}
            result = session.call_tool(tool, parsed.get("args") or {},
                                       parsed.get("idempotency_key") or f"{tool}-{round_no}", f"llm-{round_no}")
            messages.append({"role": "assistant", "content": content})
            messages.append({"role": "user", "content": json.dumps({"tool_result": result})})
        return {"type": "finish", "text": "Tool round limit reached."}
