"""Optional provider-backed agent (OpenAI-compatible chat completions).

Disabled unless OPENAI_API_KEY / FALSIFY_PROVIDER_MODEL are configured.
Deterministic demo and CI never call this adapter. Tool calls are issued
only through the trial-scoped session, and usage is reported back to the
coordinator via handle['usage'] when the provider returns it.
"""

from __future__ import annotations

import json
import os
from typing import Any

import httpx


class LlmAdapter:
    name = "llm"

    def __init__(self, config: dict | None = None):
        cfg = config or {}
        self.model = cfg.get("model") or os.environ.get("FALSIFY_PROVIDER_MODEL", "")
        self.api_key = os.environ.get("OPENAI_API_KEY", "")
        self.base_url = cfg.get("base_url") or os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
        if not self.model or not self.api_key:
            raise ValueError("llm adapter requires FALSIFY_PROVIDER_MODEL and OPENAI_API_KEY")
        self.max_tool_rounds = int(cfg.get("max_tool_rounds", 8))

    def start(self, visible_task, tool_manifest, session):
        return {"task": visible_task, "tools": tool_manifest, "session": session, "messages": [], "usage": None}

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
            with httpx.Client(timeout=60.0) as client:
                resp = client.post(
                    f"{self.base_url.rstrip('/')}/chat/completions",
                    headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                    json={"model": self.model, "messages": messages, "temperature": 0},
                )
                resp.raise_for_status()
                body = resp.json()
            handle["usage"] = body.get("usage")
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
