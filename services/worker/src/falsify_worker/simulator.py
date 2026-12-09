"""Scripted user simulator v1.

Sees only task-visible facts (objective, initial message, actor) and the
conversation. Never receives hidden checks, fixtures or fault rules.
"""

from __future__ import annotations

from falsify_core.scenario import ScenarioSpec


class ScriptedSimulator:
    def __init__(self, spec: ScenarioSpec):
        self.spec = spec
        self.turns = 0

    def initial_message(self) -> dict:
        return {"type": "user", "text": self.spec.visible.initial_user_message}

    def reply(self, agent_text: str) -> dict:
        self.turns += 1
        text = (agent_text or "").lower()
        for item in self.spec.simulator.clarification_replies:
            tokens = [t for t in item.intent.replace("-", "_").split("_") if len(t) > 2]
            if tokens and all(tok in text for tok in tokens):
                return {"type": "user", "text": item.reply}
        if "confirm" in text or "correct?" in text:
            for item in self.spec.simulator.clarification_replies:
                return {"type": "user", "text": item.reply}
        return {"type": "user", "text": self.spec.simulator.fallback or "Please proceed using the order details."}
