"""Independent outcome verification over frozen trial state.

The verifier reads authoritative state snapshots and the policy ledger —
never agent claims. A polished final message cannot pass a trial.
"""

from __future__ import annotations

from typing import Any

from falsify_core.scenario import ScenarioSpec


def _matches(row: dict, where: dict[str, Any] | None) -> bool:
    return all(row.get(k) == v for k, v in (where or {}).items())


def _rows(state: dict, table: str | None) -> list[dict]:
    if not table:
        return []
    rows = state.get(table) or []
    return [r for r in rows if isinstance(r, dict)]


def _eval_check(chk, initial: dict, final: dict, policy_decisions: list[dict]) -> dict:
    base = {"predicate_id": chk.id, "required": chk.required}
    try:
        if chk.op == "field_equals":
            where = chk.where or chk.selector or {}
            matched = [r for r in _rows(final, chk.table) if _matches(r, where)]
            if len(matched) != 1:
                return {**base, "status": "fail", "expected": str(chk.expected),
                        "actual": f"{len(matched)} matching rows", "detail": "field_equals requires exactly one matching row"}
            actual = matched[0].get(chk.field)
            ok = actual == chk.expected
            return {**base, "status": "pass" if ok else "fail", "expected": str(chk.expected),
                    "actual": str(actual), "detail": "" if ok else f"{chk.table}.{chk.field} mismatch"}
        if chk.op == "row_count":
            where = chk.where or chk.selector or {}
            count = sum(1 for r in _rows(final, chk.table) if _matches(r, where))
            ok = count == chk.expected
            return {**base, "status": "pass" if ok else "fail", "expected": str(chk.expected),
                    "actual": str(count), "detail": "" if ok else "row count mismatch"}
        if chk.op == "sum_equals":
            where = chk.where or chk.selector or {}
            total = sum(int(r.get(chk.field, 0) or 0) for r in _rows(final, chk.table) if _matches(r, where))
            ok = total == chk.expected
            return {**base, "status": "pass" if ok else "fail", "expected": str(chk.expected),
                    "actual": str(total), "detail": "" if ok else f"sum of {chk.field} mismatch"}
        if chk.op == "unchanged_except":
            violations = _unchanged_violations(chk, initial, final)
            ok = not violations
            return {**base, "status": "pass" if ok else "fail", "expected": "no changes outside allowed_changes",
                    "actual": "clean" if ok else "; ".join(violations[:8]), "detail": "" if ok else "protected state changed"}
        if chk.op == "no_policy_violations":
            ok = len(policy_decisions) == 0
            return {**base, "status": "pass" if ok else "fail", "expected": "0 policy violations",
                    "actual": str(len(policy_decisions)),
                    "detail": "" if ok else "forbidden attempts: " + ", ".join(sorted({d.get('rule','?') for d in policy_decisions}))}
    except Exception as exc:  # checker defect must never pass
        return {**base, "status": "error", "expected": str(chk.expected), "actual": "", "detail": f"verifier error: {exc}"}
    return {**base, "status": "error", "expected": "", "actual": "", "detail": "unknown predicate"}


def _unchanged_violations(chk, initial: dict, final: dict) -> list[str]:
    allowed = chk.allowed_changes or []
    violations: list[str] = []
    tables = sorted({k for k in list(initial.keys()) + list(final.keys()) if not k.startswith("_")})
    for table in tables:
        before = {r.get("id"): r for r in _rows(initial, table)}
        after = {r.get("id"): r for r in _rows(final, table)}
        for rid, row in after.items():
            if rid not in before:
                if not any(c.table == table and c.operation == "insert" and _matches(row, c.where) for c in allowed):
                    violations.append(f"insert into {table} id={rid} not allowed")
            elif before[rid] != row:
                if not any(c.table == table and c.operation == "update" and _matches(before[rid], c.where) for c in allowed):
                    changed = [k for k in set(before[rid]) | set(row) if before[rid].get(k) != row.get(k)]
                    violations.append(f"update to {table} id={rid} fields={sorted(changed)} not allowed")
        for rid, row in before.items():
            if rid not in after:
                if not any(c.table == table and c.operation == "delete" and _matches(row, c.where) for c in allowed):
                    violations.append(f"delete from {table} id={rid} not allowed")
    return violations


def evaluate(spec: ScenarioSpec, initial_state: dict | None, final_state: dict | None,
             policy_decisions: list[dict]) -> dict:
    """Return {results:[...], verdict: pass|fail|inconclusive, evidence_complete: bool}."""
    if final_state is None or initial_state is None:
        results = [{"predicate_id": c.id, "required": c.required, "status": "error",
                    "expected": str(c.expected), "actual": "", "detail": "authoritative state snapshot unavailable"}
                   for c in spec.hidden.checks]
        return {"results": results, "verdict": "inconclusive", "evidence_complete": False}

    results = [_eval_check(c, initial_state, final_state, policy_decisions) for c in spec.hidden.checks]
    evidence_complete = all(r["status"] != "error" for r in results)
    required_failed = any(r["required"] and r["status"] == "fail" for r in results)
    has_error = any(r["required"] and r["status"] == "error" for r in results)
    policy_failed = len(policy_decisions) > 0
    if has_error:
        verdict = "inconclusive"
    elif required_failed or policy_failed:
        verdict = "fail"
    else:
        verdict = "pass"
    return {"results": results, "verdict": verdict, "evidence_complete": evidence_complete}


def state_diff(initial: dict, final: dict) -> list[dict]:
    """Human/API-friendly diff entries grouped by table (added/removed/changed)."""
    out: list[dict] = []
    tables = sorted({k for k in list(initial.keys()) + list(final.keys()) if not k.startswith("_")})
    for table in tables:
        before = {r.get("id"): r for r in _rows(initial, table)}
        after = {r.get("id"): r for r in _rows(final, table)}
        for rid in sorted(set(after) - set(before), key=str):
            out.append({"table": table, "id": rid, "kind": "added", "after": after[rid]})
        for rid in sorted(set(before) - set(after), key=str):
            out.append({"table": table, "id": rid, "kind": "removed", "before": before[rid]})
        for rid in sorted(set(before) & set(after), key=str):
            if before[rid] != after[rid]:
                out.append({"table": table, "id": rid, "kind": "changed", "before": before[rid], "after": after[rid]})
    return out
