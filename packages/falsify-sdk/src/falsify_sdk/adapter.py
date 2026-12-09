"""Adapter protocol for customer agents (model/framework neutral).

A trusted adapter receives only the visible task and tool manifest.
It never receives hidden checks, fixtures, or verifier credentials.
"""

from __future__ import annotations

from typing import Any, Protocol


class ToolSession(Protocol):
    def call_tool(self, operation: str, args: dict, idempotency_key: str, call_id: str) -> dict: ...


class Agent(Protocol):
    """start -> step* -> finish|error; coordinator serializes turns."""

    def start(self, visible_task: dict, tool_manifest: list[str], session: ToolSession) -> Any: ...
    def step(self, handle: Any, message: dict) -> dict:
        """Return one AgentEvent: tool_request | message | finish | error."""
        ...
    def cancel(self, handle: Any) -> None: ...
    def close(self, handle: Any) -> None: ...
