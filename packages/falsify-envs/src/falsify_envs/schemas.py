"""Environment catalog: domains, tables, typed fields and public operations."""

from __future__ import annotations

from falsify_core.contracts import digest_of

# Field types: "str" | "int" | "bool"
COMMERCE_TABLES: dict[str, dict[str, str]] = {
    "customers": {"id": "str", "name": "str", "email": "str"},
    "orders": {"id": "str", "customer_id": "str", "status": "str", "eligible_refund_minor": "int", "currency": "str"},
    "payments": {"id": "str", "order_id": "str", "captured_minor": "int", "currency": "str", "status": "str"},
    "refunds": {"id": "str", "order_id": "str", "payment_id": "str", "customer_id": "str", "amount_minor": "int", "currency": "str", "status": "str"},
    "notifications": {"id": "str", "customer_id": "str", "order_id": "str", "kind": "str", "body": "str"},
}

CRM_TABLES: dict[str, dict[str, str]] = {
    "contacts": {"id": "str", "name": "str", "email": "str"},
    "cases": {"id": "str", "contact_id": "str", "owner_id": "str", "status": "str", "subject": "str", "revision": "int"},
    "tasks": {"id": "str", "case_id": "str", "title": "str", "status": "str"},
}

COMMERCE_OPERATIONS: dict[str, dict] = {
    "customers.get": {"args": {"customer_id": "str"}, "mutation": False},
    "orders.get": {"args": {"order_id": "str"}, "mutation": False},
    "payments.get": {"args": {"payment_id": "str"}, "mutation": False},
    "refunds.create": {"args": {"order_id": "str", "payment_id": "str", "amount_minor": "int", "currency": "str", "reason": "str"}, "required": ["order_id", "amount_minor", "currency"], "mutation": True},
    "refunds.list": {"args": {"order_id": "str"}, "mutation": False},
    "notifications.send": {"args": {"customer_id": "str", "order_id": "str", "kind": "str", "body": "str"}, "required": ["customer_id", "kind"], "mutation": True},
}

CRM_OPERATIONS: dict[str, dict] = {
    "contacts.get": {"args": {"contact_id": "str"}, "mutation": False},
    "cases.get": {"args": {"case_id": "str"}, "mutation": False},
    "cases.update": {"args": {"case_id": "str", "status": "str", "assignee": "str", "revision": "int"}, "required": ["case_id"], "mutation": True},
    "tasks.create": {"args": {"case_id": "str", "title": "str"}, "required": ["case_id", "title"], "mutation": True},
    "tasks.list": {"args": {"case_id": "str"}, "mutation": False},
}

CASE_TRANSITIONS: dict[str, set[str]] = {
    "open": {"in_progress", "resolved"},
    "in_progress": {"resolved", "open"},
    "resolved": set(),
}


def environment_schema(domain: str, version: str) -> dict:
    tables = COMMERCE_TABLES if domain == "commerce" else CRM_TABLES
    ops = COMMERCE_OPERATIONS if domain == "commerce" else CRM_OPERATIONS
    schema = {
        "domain": domain,
        "version": version,
        "tables": tables,
        "operations": ops,
        "fault_actions": ["timeout", "rate_limited", "unavailable", "malformed", "stale_revision"],
        "fault_stages": ["before_commit", "after_commit"],
    }
    schema["digest"] = digest_of(schema)
    return schema


def builtin_environments() -> list[dict]:
    return [
        environment_schema("commerce", "v1"),
        environment_schema("crm", "v1"),
    ]


def parse_environment_ref(ref: str) -> tuple[str, str]:
    domain, _, version = ref.partition(".")
    return domain, version or "v1"
