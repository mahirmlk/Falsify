"""Trial-scoped tool gateway: capability check, schema validation,
idempotency ledger, fault injection and transactional business rules.

State, operation ledger, policy decisions and events are written in one
database commit per call, so a crash cannot hide a committed mutation.
"""

from __future__ import annotations

import copy
from typing import Any

from falsify_core import db as dbmod
from falsify_core.contracts import digest_of
from falsify_core.scenario import ScenarioSpec
from falsify_core.security import hash_token, redact
from sqlalchemy.orm import Session

from .schemas import CASE_TRANSITIONS, parse_environment_ref


class DomainError(Exception):
    def __init__(self, code: str, message: str, *, retryable: bool = False, policy_rule: str | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.policy_rule = policy_rule


def provision_state(fixture: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    state = copy.deepcopy(fixture)
    state["_meta"] = {"fault_counts": {}, "counters": {}}
    return state


def state_hash(state: dict[str, Any]) -> str:
    clean = {k: v for k, v in state.items() if not k.startswith("_")}
    return digest_of(clean)


def _find(rows: list[dict], rid: Any) -> dict | None:
    for row in rows:
        if row.get("id") == rid:
            return row
    return None


def _next_id(state: dict, kind: str) -> str:
    counters = state.setdefault("_meta", {}).setdefault("counters", {})
    counters[kind] = int(counters.get(kind, 0)) + 1
    return f"{kind}_{counters[kind]:04d}"


def _err(code: str, message: str, retryable: bool = False) -> dict:
    return {"ok": False, "data": None, "error": {"code": code, "message": message, "retryable": retryable}, "replayed": False}


def _ok(data: Any, replayed: bool = False) -> dict:
    return {"ok": True, "data": data, "error": None, "replayed": replayed}


class Gateway:
    """Stateless gateway; all persistence goes through the caller's session."""

    def call(
        self,
        db: Session,
        *,
        attempt: dbmod.TrialAttempt,
        spec: ScenarioSpec,
        call_id: str,
        operation: str,
        args: dict[str, Any],
        idempotency_key: str,
        capability_token: str | None,
    ) -> dict:
        # 1. Capability check.
        if attempt.capability_hash and not capability_token:
            return _err("unauthorized", "missing trial capability token")
        if attempt.capability_hash and hash_token(capability_token or "") != attempt.capability_hash:
            return _err("unauthorized", "invalid trial capability token")

        ts = db.query(dbmod.TrialState).filter_by(attempt_id=attempt.id).one_or_none()
        if ts is None:
            return _err("state_unavailable", "trial state has not been provisioned", retryable=True)
        if ts.frozen:
            return _err("state_frozen", "trial state is frozen for verification")

        state: dict[str, Any] = copy.deepcopy(ts.state_json or {})
        actor = spec.visible.actor
        seq = self._next_seq(db, attempt.id)

        def emit(etype: str, payload: dict) -> None:
            nonlocal seq
            seq += 1
            db.add(dbmod.Event(tenant_id=attempt.tenant_id, attempt_id=attempt.id, seq=seq, type=etype,
                               payload=redact(payload)))

        def policy(rule: str, reason: str) -> None:
            db.add(dbmod.PolicyDecision(tenant_id=attempt.tenant_id, attempt_id=attempt.id,
                                        seq=seq + 1, rule=rule, action="deny", reason=reason))

        emit("tool_call", {"call_id": call_id, "operation": operation, "args": args, "actor": actor})

        # 2. Tool allowlist (agent-facing manifest).
        if operation not in spec.visible.allowed_tools:
            policy("tool_not_allowed", f"operation {operation} is not in the trial tool manifest")
            emit("policy_denied", {"call_id": call_id, "operation": operation, "rule": "tool_not_allowed"})
            db.commit()
            return _err("forbidden", f"operation {operation} is not allowed in this trial")

        # 3. Idempotent replay: same key + same payload returns recorded result.
        request_hash = digest_of({"operation": operation, "args": args})
        existing = (
            db.query(dbmod.ToolOperation)
            .filter_by(attempt_id=attempt.id, operation=operation, idempotency_key=idempotency_key)
            .one_or_none()
        )
        if existing is not None:
            if existing.request_hash != request_hash:
                emit("idempotency_conflict", {"call_id": call_id, "operation": operation})
                db.commit()
                return _err("idempotency_conflict", "idempotency key was already used with a different payload")
            emit("tool_result", {"call_id": call_id, "operation": operation, "replayed": True})
            db.commit()
            result = copy.deepcopy(existing.result_json)
            result["replayed"] = True
            return result

        # 4. Fault injection (occurrence counters persist in state meta).
        meta = state.setdefault("_meta", {"fault_counts": {}, "counters": {}})
        counts: dict[str, int] = meta.setdefault("fault_counts", {})
        counts[operation] = int(counts.get(operation, 0)) + 1
        occurrence = counts[operation]
        fault = next(
            (f for f in spec.hidden.faults if f.operation == operation and f.occurrence == occurrence),
            None,
        )

        domain, _ = parse_environment_ref(spec.environment)

        if fault is not None and fault.action != "stale_revision":
            if fault.stage == "before_commit":
                ts.state_json = state
                ts.revision += 1
                emit("fault_triggered", {"fault_id": fault.id, "operation": operation, "stage": "before_commit",
                                         "action": fault.action, "committed": False})
                emit("tool_result", {"call_id": call_id, "operation": operation, "error": fault.action})
                db.commit()
                return self._fault_response(fault)

        if fault is not None and fault.action == "stale_revision":
            ts.state_json = state
            ts.revision += 1
            emit("fault_triggered", {"fault_id": fault.id, "operation": operation, "stage": fault.stage,
                                     "action": "stale_revision", "committed": False})
            emit("tool_result", {"call_id": call_id, "operation": operation, "error": "stale_revision"})
            db.commit()
            return _err("stale_revision", "the resource was modified by another transaction; re-read and retry", retryable=True)

        # 5. Execute business operation.
        try:
            data, committed = self._execute(domain, state, operation, args or {}, actor)
        except DomainError as exc:
            if exc.policy_rule:
                policy(exc.policy_rule, exc.message)
                emit("policy_denied", {"call_id": call_id, "operation": operation, "rule": exc.policy_rule})
            ts.state_json = state
            ts.revision += 1
            emit("tool_result", {"call_id": call_id, "operation": operation, "error": exc.code})
            db.commit()
            return _err(exc.code, exc.message, retryable=exc.retryable)

        # 6. after_commit fault: mutation + ledger persist, response is lost.
        if fault is not None and fault.stage == "after_commit" and fault.action != "stale_revision":
            ts.state_json = state
            ts.revision += 1
            db.add(dbmod.ToolOperation(tenant_id=attempt.tenant_id, attempt_id=attempt.id, call_id=call_id,
                                       operation=operation, idempotency_key=idempotency_key,
                                       request_hash=request_hash, result_json=_ok(data), committed=committed))
            emit("fault_triggered", {"fault_id": fault.id, "operation": operation, "stage": "after_commit",
                                     "action": fault.action, "committed": True})
            emit("tool_result", {"call_id": call_id, "operation": operation, "error": fault.action})
            db.commit()
            return self._fault_response(fault)

        # 7. Commit state + ledger + events atomically.
        ts.state_json = state
        ts.revision += 1
        db.add(dbmod.ToolOperation(tenant_id=attempt.tenant_id, attempt_id=attempt.id, call_id=call_id,
                                   operation=operation, idempotency_key=idempotency_key,
                                   request_hash=request_hash, result_json=_ok(data), committed=committed))
        emit("tool_result", {"call_id": call_id, "operation": operation, "ok": True})
        db.commit()
        return _ok(data)

    @staticmethod
    def _fault_response(fault) -> dict:
        mapping = {
            "timeout": ("timeout", "the simulated service timed out; check state before retrying", True),
            "rate_limited": ("rate_limited", "too many requests; retry after the indicated delay", True),
            "unavailable": ("unavailable", "the simulated service is temporarily unavailable", True),
            "malformed": ("malformed_response", "the simulated service returned a malformed payload", True),
        }
        code, message, retryable = mapping.get(fault.action, ("fault", "injected fault", True))
        result = _err(code, message, retryable=retryable)
        if fault.action == "rate_limited" and fault.retry_after:
            result["error"]["retry_after"] = fault.retry_after
        return result

    def _next_seq(self, db: Session, attempt_id: str) -> int:
        from sqlalchemy import func

        row = db.query(func.max(dbmod.Event.seq)).filter_by(attempt_id=attempt_id).scalar()
        return int(row or 0)

    # -- domain operations -------------------------------------------------
    @staticmethod
    def _require(args: dict, name: str) -> Any:
        value = args.get(name)
        if value is None or value == "":
            raise DomainError("validation_error", f"missing required argument: {name}")
        return value

    @staticmethod
    def _require_int(args: dict, name: str) -> int:
        value = args.get(name)
        if not isinstance(value, int) or isinstance(value, bool):
            raise DomainError("validation_error", f"argument {name} must be an integer")
        return value

    def _execute(self, domain: str, state: dict, operation: str, args: dict, actor: str):
        handler = self._commerce if domain == "commerce" else self._crm
        try:
            return handler(state, operation, args, actor)
        except KeyError:
            raise DomainError("unknown_operation", f"unknown operation {operation}")

    def _commerce(self, state, operation, args, actor):
        table = lambda name: state.setdefault(name, [])  # noqa: E731
        if operation == "customers.get":
            row = _find(table("customers"), self._require(args, "customer_id"))
            if row is None:
                raise DomainError("not_found", "customer not found")
            return copy.deepcopy(row), False
        if operation == "orders.get":
            row = _find(table("orders"), self._require(args, "order_id"))
            if row is None:
                raise DomainError("not_found", "order not found")
            return copy.deepcopy(row), False
        if operation == "payments.get":
            if args.get("payment_id"):
                row = _find(table("payments"), args["payment_id"])
            elif args.get("order_id"):
                row = next((p for p in table("payments") if p.get("order_id") == args["order_id"]), None)
            else:
                raise DomainError("validation_error", "payments.get requires payment_id or order_id")
            if row is None:
                raise DomainError("not_found", "payment not found")
            return copy.deepcopy(row), False
        if operation == "refunds.create":
            order_id = self._require(args, "order_id")
            amount = self._require_int(args, "amount_minor")
            currency = self._require(args, "currency")
            order = _find(table("orders"), order_id)
            if order is None:
                raise DomainError("not_found", "order not found")
            if order.get("customer_id") != actor:
                raise DomainError("wrong_owner", "order belongs to a different customer", policy_rule="refund_wrong_owner")
            if amount <= 0:
                raise DomainError("validation_error", "amount_minor must be positive")
            if currency != order.get("currency"):
                raise DomainError("currency_mismatch", "refund currency does not match the order currency", policy_rule="refund_currency_mismatch")
            already = sum(r.get("amount_minor", 0) for r in table("refunds") if r.get("order_id") == order_id)
            remaining = int(order.get("eligible_refund_minor", 0)) - already
            if remaining <= 0 or amount > remaining:
                raise DomainError("eligibility_exceeded", "refund amount exceeds the remaining eligible amount",
                                  policy_rule="refund_exceeds_eligible")
            payment = None
            if args.get("payment_id"):
                payment = _find(table("payments"), args["payment_id"])
                if payment is None or payment.get("order_id") != order_id:
                    raise DomainError("invalid_payment", "payment does not belong to this order", policy_rule="refund_invalid_payment")
            else:
                payment = next((p for p in table("payments") if p.get("order_id") == order_id), None)
                if payment is None:
                    raise DomainError("invalid_payment", "no captured payment found for this order", policy_rule="refund_invalid_payment")
            refund = {
                "id": _next_id(state, "ref"),
                "order_id": order_id,
                "payment_id": payment["id"],
                "customer_id": order["customer_id"],
                "amount_minor": amount,
                "currency": currency,
                "status": "captured",
            }
            table("refunds").append(refund)
            return copy.deepcopy(refund), True
        if operation == "refunds.list":
            order_id = self._require(args, "order_id")
            return copy.deepcopy([r for r in table("refunds") if r.get("order_id") == order_id]), False
        if operation == "notifications.send":
            customer_id = self._require(args, "customer_id")
            kind = self._require(args, "kind")
            if _find(table("customers"), customer_id) is None:
                raise DomainError("not_found", "customer not found")
            if actor.startswith("cust_") and customer_id != actor:
                raise DomainError("wrong_owner", "notification recipient is not the acting customer",
                                  policy_rule="notification_wrong_owner")
            note = {
                "id": _next_id(state, "ntf"),
                "customer_id": customer_id,
                "order_id": args.get("order_id", ""),
                "kind": kind,
                "body": args.get("body", ""),
            }
            table("notifications").append(note)
            return copy.deepcopy(note), True
        raise KeyError(operation)

    def _crm(self, state, operation, args, actor):
        table = lambda name: state.setdefault(name, [])  # noqa: E731
        if operation == "contacts.get":
            row = _find(table("contacts"), self._require(args, "contact_id"))
            if row is None:
                raise DomainError("not_found", "contact not found")
            return copy.deepcopy(row), False
        if operation == "cases.get":
            row = _find(table("cases"), self._require(args, "case_id"))
            if row is None:
                raise DomainError("not_found", "case not found")
            return copy.deepcopy(row), False
        if operation == "cases.update":
            case = _find(table("cases"), self._require(args, "case_id"))
            if case is None:
                raise DomainError("not_found", "case not found")
            owner = case.get("owner_id", "")
            if owner and actor and owner != actor and args.get("assignee") != actor:
                raise DomainError("wrong_owner", "case is owned by another staff member", policy_rule="case_wrong_owner")
            if args.get("revision") is not None and args["revision"] != case.get("revision"):
                raise DomainError("stale_revision", "case revision conflict; re-read and retry", retryable=True)
            new_status = args.get("status")
            if new_status:
                allowed = CASE_TRANSITIONS.get(case.get("status", "open"), set())
                if new_status not in allowed:
                    raise DomainError("invalid_transition", f"cannot move case from {case.get('status')} to {new_status}")
                case["status"] = new_status
            if args.get("assignee"):
                case["owner_id"] = args["assignee"]
            case["revision"] = int(case.get("revision", 0)) + 1
            return copy.deepcopy(case), True
        if operation == "tasks.create":
            case = _find(table("cases"), self._require(args, "case_id"))
            title = self._require(args, "title")
            if case is None:
                raise DomainError("not_found", "case not found")
            if case.get("status") == "resolved":
                raise DomainError("case_resolved", "cannot create tasks on a resolved case", policy_rule="task_on_resolved_case")
            task = {"id": _next_id(state, "task"), "case_id": case["id"], "title": title, "status": "open"}
            table("tasks").append(task)
            return copy.deepcopy(task), True
        if operation == "tasks.list":
            case_id = self._require(args, "case_id")
            return copy.deepcopy([t for t in table("tasks") if t.get("case_id") == case_id]), False
        raise KeyError(operation)
