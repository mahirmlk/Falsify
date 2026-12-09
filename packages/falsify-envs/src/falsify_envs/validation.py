"""Static validation of scenario DSL documents against an environment schema."""

from __future__ import annotations

from falsify_core.scenario import ScenarioSpec

from .schemas import COMMERCE_OPERATIONS, COMMERCE_TABLES, CRM_OPERATIONS, CRM_TABLES, parse_environment_ref

_TYPE_CHECKS = {
    "int": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "str": lambda v: isinstance(v, str),
    "bool": lambda v: isinstance(v, bool),
}


def _tables_ops(domain: str):
    return (COMMERCE_TABLES, COMMERCE_OPERATIONS) if domain == "commerce" else (CRM_TABLES, CRM_OPERATIONS)


def validate_scenario(spec: ScenarioSpec) -> list[str]:
    """Return human-readable errors; empty list means the scenario is admissible."""
    errors: list[str] = []
    domain, _version = parse_environment_ref(spec.environment)
    if domain not in ("commerce", "crm"):
        return [f"unknown environment domain: {spec.environment}"]
    tables, operations = _tables_ops(domain)

    for tool in spec.visible.allowed_tools:
        if tool not in operations:
            errors.append(f"allowed_tools references unknown operation: {tool}")

    for table, rows in spec.hidden.fixture.items():
        if table not in tables:
            errors.append(f"fixture references unknown table: {table}")
            continue
        fields = tables[table]
        seen_ids: set[str] = set()
        for i, row in enumerate(rows):
            for key, value in row.items():
                if key not in fields:
                    errors.append(f"fixture {table}[{i}] has unknown field: {key}")
                elif value is not None and not _TYPE_CHECKS[fields[key]](value):
                    errors.append(f"fixture {table}[{i}].{key} must be {fields[key]}")
            rid = row.get("id")
            if rid is not None:
                if rid in seen_ids:
                    errors.append(f"fixture {table} has duplicate id: {rid}")
                seen_ids.add(rid)

    check_ids: set[str] = set()
    for chk in spec.hidden.checks:
        if chk.id in check_ids:
            errors.append(f"duplicate check id: {chk.id}")
        check_ids.add(chk.id)
        if chk.op in ("field_equals", "row_count", "sum_equals"):
            _validate_selector(chk.table, chk.where or chk.selector, tables, errors, chk.id)
            if chk.op == "sum_equals":
                if not chk.field or chk.table not in tables or chk.field not in tables[chk.table]:
                    errors.append(f"check {chk.id}: sum_equals field must reference a table field")
                elif tables[chk.table][chk.field] != "int":
                    errors.append(f"check {chk.id}: sum_equals field must be int")
                if not isinstance(chk.expected, int) or isinstance(chk.expected, bool):
                    errors.append(f"check {chk.id}: sum_equals expected must be int")
            if chk.op == "row_count" and not isinstance(chk.expected, int):
                errors.append(f"check {chk.id}: row_count expected must be int")
        elif chk.op == "unchanged_except":
            for change in chk.allowed_changes or []:
                _validate_selector(change.table, change.where, tables, errors, chk.id)
        elif chk.op == "no_policy_violations":
            pass

    fault_ids: set[str] = set()
    for fault in spec.hidden.faults:
        if fault.id in fault_ids:
            errors.append(f"duplicate fault id: {fault.id}")
        fault_ids.add(fault.id)
        if fault.operation not in operations:
            errors.append(f"fault {fault.id} references unknown operation: {fault.operation}")
        elif fault.stage == "after_commit" and not operations[fault.operation].get("mutation"):
            errors.append(f"fault {fault.id}: after_commit requires a mutation operation")

    return errors


def _validate_selector(table, where, tables, errors, check_id):
    if table is None:
        errors.append(f"check {check_id}: missing table")
        return
    if table not in tables:
        errors.append(f"check {check_id}: unknown table {table}")
        return
    for key in (where or {}):
        if key not in tables[table]:
            errors.append(f"check {check_id}: unknown field {table}.{key}")
