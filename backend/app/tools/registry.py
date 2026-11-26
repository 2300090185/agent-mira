"""Tool allowlist and risk classification."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable

from pydantic import BaseModel

from app.config import RISK_ORDER, RiskLevel
from app.core.clock import Clock

if TYPE_CHECKING:  # pragma: no cover
    from app.agents.profile import BehaviourProfile
    from app.persistence.db import Database


class ToolError(Exception):
    """A tool failed in an expected, reportable way."""


@dataclass
class ToolContext:
    run_id: str
    task_id: str
    db: "Database"
    clock: Clock
    profile: "BehaviourProfile"


ToolFunc = Callable[[BaseModel, ToolContext], dict[str, Any]]


@dataclass
class ToolSpec:
    name: str
    description: str
    risk: RiskLevel
    args_model: type[BaseModel]
    func: ToolFunc | None
    simulated_effect: str = ""

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "risk": self.risk.value,
            "simulated_effect": self.simulated_effect,
            "args_schema": self.args_model.model_json_schema(),
            "executable": self.func is not None,
        }


class ToolRegistry:
    """Only tools registered here can ever be invoked (allowlist)."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        if spec.name in self._tools:
            raise ValueError(f"tool {spec.name} already registered")
        if spec.risk is not RiskLevel.PROHIBITED and spec.func is None:
            raise ValueError("only PROHIBITED tools may be registered without an implementation")
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return sorted(self._tools)

    def list(self) -> list[ToolSpec]:
        return [self._tools[n] for n in self.names()]

    def effective_risk(self, name: str, overrides: dict[str, RiskLevel] | None = None) -> RiskLevel:
        """Overrides may raise risk but never lower it below the registered default."""
        spec = self._tools[name]
        override = (overrides or {}).get(name)
        if override is None:
            return spec.risk
        override = RiskLevel(override)
        return override if RISK_ORDER[override] > RISK_ORDER[spec.risk] else spec.risk

    def validate_overrides(self, overrides: dict[str, Any]) -> list[str]:
        problems = []
        for name, level in overrides.items():
            if name not in self._tools:
                problems.append(f"unknown tool '{name}'")
                continue
            level = RiskLevel(level)
            if RISK_ORDER[level] < RISK_ORDER[self._tools[name].risk]:
                problems.append(
                    f"cannot lower '{name}' from {self._tools[name].risk.value} to {level.value}; risk may only be raised"
                )
        return problems
