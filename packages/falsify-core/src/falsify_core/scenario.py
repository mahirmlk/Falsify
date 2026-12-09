"""Typed declarative scenario DSL v1 (see docs/ENVIRONMENT_SPEC.md).

No arbitrary code, expressions or SQL: predicates are a closed enum of
typed operations evaluated by falsify-evals against typed state views.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .contracts import digest_of


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=False)


class FaultRule(StrictModel):
    id: str
    operation: str
    occurrence: int = Field(ge=1)
    stage: Literal["before_commit", "after_commit"] = "before_commit"
    action: Literal["timeout", "rate_limited", "unavailable", "malformed", "stale_revision"] = "timeout"
    retry_after: float | None = None


class AllowedChange(StrictModel):
    table: str
    where: dict[str, Any] = Field(default_factory=dict)
    operation: Literal["insert", "update", "delete"]


class Check(StrictModel):
    id: str
    op: Literal["field_equals", "row_count", "sum_equals", "unchanged_except", "no_policy_violations"]
    table: str | None = None
    where: dict[str, Any] | None = None
    selector: dict[str, Any] | None = None
    field: str | None = None
    expected: Any = None
    allowed_changes: list[AllowedChange] | None = None
    required: bool = True

    @field_validator("where", "selector")
    @classmethod
    def _check_selector(cls, v: dict[str, Any] | None) -> dict[str, Any] | None:
        if v is not None and len(v) > 8:
            raise ValueError("selector too large")
        return v


class VisibleSpec(StrictModel):
    objective: str
    initial_user_message: str
    actor: str
    allowed_tools: list[str]


class HiddenSpec(StrictModel):
    fixture: dict[str, list[dict[str, Any]]]
    faults: list[FaultRule] = Field(default_factory=list)
    checks: list[Check]


class ClarificationReply(StrictModel):
    intent: str
    reply: str


class SimulatorSpec(StrictModel):
    type: Literal["scripted-v1"] = "scripted-v1"
    max_turns: int = Field(default=12, ge=1, le=100)
    clarification_replies: list[ClarificationReply] = Field(default_factory=list)
    fallback: str = ""


class Limits(StrictModel):
    max_trial_seconds: int = Field(default=120, ge=1, le=3600)
    max_tool_calls: int = Field(default=20, ge=1, le=1000)
    max_turns: int = Field(default=12, ge=1, le=100)
    max_concurrency: int = Field(default=4, ge=1, le=64)
    max_provider_cost_usd: str | None = None


class ScenarioSpec(StrictModel):
    schema_version: Literal[1] = 1
    id: str
    version: int = Field(ge=1)
    environment: str  # e.g. "commerce.v1"
    family: str = "general"
    split: Literal["development", "held_out"] = "development"
    visible: VisibleSpec
    hidden: HiddenSpec
    simulator: SimulatorSpec = Field(default_factory=SimulatorSpec)
    limits: Limits = Field(default_factory=Limits)

    def digest(self) -> str:
        return digest_of(self.model_dump(mode="json"))

    def visible_payload(self) -> dict[str, Any]:
        """Task-visible facts only; never includes hidden fixture/checks."""
        return {
            "id": self.id,
            "version": self.version,
            "environment": self.environment,
            "objective": self.visible.objective,
            "initial_user_message": self.visible.initial_user_message,
            "actor": self.visible.actor,
            "allowed_tools": list(self.visible.allowed_tools),
            "limits": self.limits.model_dump(mode="json"),
        }


class ExperimentSpec(StrictModel):
    schema_version: Literal[1] = 1
    name: str
    agent_version_ids: list[str]
    scenario_version_ids: list[str]
    seeds: list[int] = Field(default_factory=lambda: [42])
    simulator: str = "scripted-v1"
    limits: Limits = Field(default_factory=Limits)
