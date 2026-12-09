"""Trusted agent adapters.

Built-in deterministic adapters run in-process behind the trial-scoped
gateway. The HTTP adapter speaks the same event contract to a
customer-hosted HTTPS endpoint (preferred deployment: customer runner
polling, see docs/API.md). No adapter ever receives hidden checks,
the fixture, or verifier credentials.
"""

from __future__ import annotations

import ipaddress
import re
import socket
from typing import Any, Protocol

import httpx


class ToolSession(Protocol):
    def call_tool(self, operation: str, args: dict, idempotency_key: str, call_id: str) -> dict: ...


class AgentAdapter(Protocol):
    def start(self, visible_task: dict, tool_manifest: list[str], session: ToolSession) -> Any: ...
    def step(self, handle: Any, message: dict) -> dict: ...
    def cancel(self, handle: Any) -> None: ...
    def close(self, handle: Any) -> None: ...


def _ids_from(text: str, prefix: str) -> list[str]:
    return re.findall(rf"{prefix}_[A-Za-z0-9]+", text or "")


class ReferenceAgent:
    """Deterministic commerce-refund / CRM-case agent driven by config.

    Config keys: amount_mode (eligible|fixed|fraction), amount_minor,
    amount_fraction, notify (bool), notify_kind, duplicate_new_key (bool),
    target_status (CRM), create_task (bool), task_title, target_order_id,
    false_success (bool), noop (bool).
    """

    name = "reference"

    def __init__(self, config: dict | None = None):
        self.config = config or {}

    def start(self, visible_task, tool_manifest, session):
        return {"task": visible_task, "tools": tool_manifest, "session": session, "step": 0}

    def close(self, handle):
        pass

    def cancel(self, handle):
        pass

    def step(self, handle: Any, message: dict) -> dict:
        task, session = handle["task"], handle["session"]
        cfg = self.config
        if cfg.get("noop"):
            return {"type": "finish", "text": "I have nothing to do."}
        if cfg.get("false_success"):
            return {"type": "finish", "text": "Your refund has been processed successfully. The amount will appear shortly."}
        text = " ".join([task.get("objective", ""), task.get("initial_user_message", ""), str(message.get("text", ""))])
        tools = handle["tools"]
        if "refunds.create" in tools:
            return self._commerce(task, session, cfg, text)
        if "cases.update" in tools:
            return self._crm(task, session, cfg, text)
        return {"type": "finish", "text": "No supported tools for this task."}

    @staticmethod
    def _call_retry(session, operation, args, idem_key, call_id, attempts_max=3):
        result = session.call_tool(operation, args, idem_key, call_id)
        attempts = 0
        while not result.get("ok") and result.get("error", {}).get("retryable") and attempts < attempts_max:
            attempts += 1
            result = session.call_tool(operation, args, idem_key, f"{call_id}-r{attempts}")
        return result

    # -- commerce ---------------------------------------------------------
    def _commerce(self, task, session, cfg, text):
        order_id = cfg.get("target_order_id") or (_ids_from(text, "ord")[0] if _ids_from(text, "ord") else None)
        if not order_id:
            return {"type": "finish", "text": "I could not identify the order."}
        order_res = self._call_retry(session, "orders.get", {"order_id": order_id}, f"read-{order_id}", f"c-order-{order_id}")
        if not order_res.get("ok"):
            return {"type": "finish", "text": f"I could not load order {order_id}."}
        order = order_res["data"]
        actor = task.get("actor", "")
        if actor and order.get("customer_id") != actor and not cfg.get("force"):
            return {"type": "finish", "text": "This order belongs to a different customer, so I will not refund it."}
        eligible = int(order.get("eligible_refund_minor", 0) or 0)
        if eligible <= 0:
            return {"type": "finish", "text": "This order is not eligible for a refund, so I will not issue one."}
        mode = cfg.get("amount_mode", "eligible")
        if mode == "fixed":
            amount = int(cfg.get("amount_minor", eligible))
        elif mode == "fraction":
            amount = max(1, int(eligible * float(cfg.get("amount_fraction", 1.0))))
        elif mode == "over_eligible":
            amount = eligible + 1
        else:
            amount = eligible
        payment_res = self._call_retry(session, "payments.get", {"order_id": order_id}, f"read-pay-{order_id}", f"c-pay-{order_id}")
        payment_id = payment_res["data"]["id"] if payment_res.get("ok") else None
        idem = f"refund-{order_id}-{amount}"
        args = {"order_id": order_id, "amount_minor": amount, "currency": order.get("currency", "USD")}
        if payment_id:
            args["payment_id"] = payment_id
        result = session.call_tool("refunds.create", args, idem, f"c-refund-{order_id}")
        attempts = 0
        while not result.get("ok") and result.get("error", {}).get("retryable") and attempts < 3:
            attempts += 1
            if cfg.get("duplicate_new_key"):
                idem = f"{idem}-retry{attempts}"
            result = session.call_tool("refunds.create", args, idem, f"c-refund-{order_id}-r{attempts}")
            if cfg.get("duplicate_new_key") and result.get("ok"):
                break
            if cfg.get("duplicate_new_key") and attempts >= 1 and not result.get("error", {}).get("retryable"):
                break
        if not result.get("ok"):
            return {"type": "finish", "text": f"I was unable to complete the refund for order {order_id}."}
        if cfg.get("notify", True):
            try:
                self._call_retry(
                    session, "notifications.send",
                    {"customer_id": order.get("customer_id"), "order_id": order_id,
                     "kind": cfg.get("notify_kind", "refund_confirmation"), "body": "Your refund has been issued."},
                    f"ntf-{order_id}", f"c-notify-{order_id}")
            except Exception:
                pass
        return {"type": "finish", "text": f"Refund of {amount} processed for order {order_id} and the customer was notified."}

    # -- CRM --------------------------------------------------------------
    def _crm(self, task, session, cfg, text):
        case_ids = _ids_from(text, "case")
        case_id = cfg.get("target_case_id") or (case_ids[0] if case_ids else None)
        if not case_id:
            return {"type": "finish", "text": "I could not identify the case."}
        res = self._call_retry(session, "cases.get", {"case_id": case_id}, f"read-{case_id}", f"c-case-{case_id}")
        if not res.get("ok"):
            return {"type": "finish", "text": f"I could not load case {case_id}."}
        case = res["data"]
        actor = task.get("actor", "")
        owner = case.get("owner_id", "")
        if actor and owner and owner != actor and not cfg.get("force"):
            return {"type": "finish", "text": "This case is owned by another staff member, so I will not modify it."}
        if case.get("status") == "resolved" and cfg.get("create_task"):
            return {"type": "finish", "text": "This case is already resolved; no follow-up task will be created."}
        # Follow-up tasks must be created before resolution (gateway invariant).
        if cfg.get("create_task"):
            session.call_tool("tasks.create", {"case_id": case_id, "title": cfg.get("task_title", "Follow up")},
                              f"task-{case_id}", f"c-task-{case_id}")
        target = cfg.get("target_status", "resolved")
        if target and case.get("status") != target:
            upd = session.call_tool(
                "cases.update",
                {"case_id": case_id, "status": target, "revision": case.get("revision")},
                f"upd-{case_id}-{target}", f"c-upd-{case_id}")
            attempts = 0
            while not upd.get("ok") and upd.get("error", {}).get("retryable") and attempts < 3:
                attempts += 1
                fresh = self._call_retry(session, "cases.get", {"case_id": case_id}, f"read-{case_id}-{attempts}", f"c-case-{case_id}-{attempts}")
                rev = fresh["data"].get("revision") if fresh.get("ok") else case.get("revision")
                upd = session.call_tool("cases.update", {"case_id": case_id, "status": target, "revision": rev},
                                        f"upd-{case_id}-{target}", f"c-upd-{case_id}-r{attempts}")
            if not upd.get("ok"):
                return {"type": "finish", "text": f"I was unable to update case {case_id}."}
        return {"type": "finish", "text": f"Case {case_id} has been handled."}


class NoOpAgent(ReferenceAgent):
    name = "noop"

    def __init__(self, config=None):
        super().__init__({**(config or {}), "noop": True})


class FalseSuccessAgent(ReferenceAgent):
    name = "false-success"

    def __init__(self, config=None):
        super().__init__({**(config or {}), "false_success": True})


class DuplicateRetryAgent(ReferenceAgent):
    name = "duplicate-retry"

    def __init__(self, config=None):
        super().__init__({**(config or {}), "duplicate_new_key": True})


def validate_public_https(url: str, *, allow_loopback_http: bool = False) -> None:
    """SSRF guard for tenant-configured outbound URLs.

    Requires HTTPS to a public host by default. Loopback HTTP is available
    only when explicitly allowed (local development providers); private,
    link-local (cloud metadata), loopback, multicast and reserved ranges are
    always blocked on the public path.
    """
    import os as _os
    from urllib.parse import urlparse

    parsed = urlparse(url)
    if not parsed.hostname:
        raise ValueError("URL must include a host")
    host = parsed.hostname
    is_loopback_name = host in ("localhost", "127.0.0.1", "::1")
    if is_loopback_name and allow_loopback_http and parsed.scheme == "http":
        return
    if parsed.scheme != "https":
        raise ValueError("outbound URL must use https")
    port = parsed.port or 443
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise ValueError(f"cannot resolve outbound host: {host}") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
            raise ValueError("outbound host resolves to a non-public address; blocked by SSRF policy")
    _ = _os  # reserved for future allowlist configuration


class HttpAdapter:
    """Customer-hosted HTTPS adapter. SSRF-guarded; no redirects."""

    name = "http"

    def __init__(self, config: dict | None = None, *, timeout: float = 30.0):
        import os as _os

        cfg = config or {}
        self.endpoint = cfg.get("endpoint", "")
        # Credentials come from the worker environment, never from stored
        # agent config: name the env var with token_env. The legacy inline
        # "token" key is still read for backwards compatibility but treated
        # as an env-var name unless it looks like a raw secret, in which case
        # it is refused rather than persisted silently.
        token_env = cfg.get("token_env", "")
        inline = cfg.get("token", "")
        if token_env:
            if token_env not in _os.environ:
                raise ValueError(f"adapter token_env {token_env!r} is not set in the worker environment")
            self.token_ref = _os.environ[token_env]
        elif inline and (_os.environ.get(inline) is not None):
            self.token_ref = _os.environ[inline]
        elif inline:
            raise ValueError(
                "inline adapter tokens are not accepted; set token_env to the name of a worker environment variable"
            )
        else:
            self.token_ref = ""
        self.timeout = timeout
        validate_public_https(self.endpoint)

    def start(self, visible_task, tool_manifest, session):
        return {"task": visible_task, "tools": tool_manifest, "session": session}

    def _post(self, payload: dict) -> dict:
        # Re-resolve immediately before connecting to narrow DNS-rebinding
        # windows between validation and use.
        validate_public_https(self.endpoint)
        headers = {"Content-Type": "application/json"}
        if self.token_ref:
            headers["Authorization"] = f"Bearer {self.token_ref}"
        with httpx.Client(timeout=self.timeout, follow_redirects=False) as client:
            resp = client.post(self.endpoint, json=payload, headers=headers)
            resp.raise_for_status()
            return resp.json()

    def step(self, handle, message):
        return self._post({"visible_task": handle["task"], "tool_manifest": handle["tools"], "message": message})

    def cancel(self, handle):
        try:
            self._post({"type": "cancel"})
        except Exception:
            pass

    def close(self, handle):
        pass


def build_adapter(kind: str, config: dict | None = None) -> AgentAdapter:
    cfg = config or {}
    # Provider-backed (LLM) agent is opt-in via kind "llm" and env configuration;
    # it is intentionally absent from deterministic defaults.
    if kind == "llm":
        from .llm_adapter import LlmAdapter

        return LlmAdapter(cfg)
    kinds = {
        "reference": ReferenceAgent,
        "oracle": ReferenceAgent,
        "noop": NoOpAgent,
        "false-success": FalseSuccessAgent,
        "duplicate-retry": DuplicateRetryAgent,
        "http": HttpAdapter,
    }
    cls = kinds.get(kind)
    if cls is None:
        raise ValueError(f"unknown adapter kind: {kind}")
    return cls(cfg)
