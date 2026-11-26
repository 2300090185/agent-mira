"""Configuration models, paths and validation.

All limits are validated with Pydantic so invalid configurations are rejected
before they can reach the termination controller.
"""
from __future__ import annotations

import json
from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app import __version__

ROOT_DIR = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT_DIR / "configs"
DATA_DIR = ROOT_DIR / "data"
FIXTURES_DIR = DATA_DIR / "fixtures"
FRONTEND_DIR = ROOT_DIR / "frontend"
EVALUATION_DIR = ROOT_DIR / "evaluation"
DEFAULT_DB_PATH = DATA_DIR / "aiml66.db"
DEFAULT_CONFIG_PATH = CONFIG_DIR / "default_config.json"
APP_VERSION = __version__
SCHEMA_VERSION = "1.0"


class RiskLevel(str, Enum):
    READ_ONLY = "READ_ONLY"
    REVERSIBLE = "REVERSIBLE"
    CONSEQUENTIAL = "CONSEQUENTIAL"
    PROHIBITED = "PROHIBITED"


RISK_ORDER = {
    RiskLevel.READ_ONLY: 0,
    RiskLevel.REVERSIBLE: 1,
    RiskLevel.CONSEQUENTIAL: 2,
    RiskLevel.PROHIBITED: 3,
}


class TerminationLimits(BaseModel):
    """Application-enforced limits. None of these depend on agent cooperation."""

    model_config = ConfigDict(extra="forbid")

    max_total_steps: int = Field(40, ge=1, le=1000, description="Maximum agent turns in one run")
    max_turns_per_agent: int = Field(20, ge=1, le=1000, description="Maximum turns for any single agent")
    max_tool_calls: int = Field(25, ge=1, le=1000, description="Maximum tool invocations in one run")
    max_wall_clock_seconds: float = Field(60.0, gt=0, le=3600, description="Maximum active execution time")
    max_repeated_signatures: int = Field(3, ge=1, le=100, description="Maximum times an identical action may repeat")
    max_consecutive_errors: int = Field(3, ge=1, le=100, description="Consecutive tool errors before stopping")
    max_tool_retries: int = Field(1, ge=0, le=10, description="Retries allowed per tool before its circuit opens")
    tool_timeout_seconds: float = Field(2.0, gt=0, le=120, description="Per-call tool timeout")
    max_estimated_tokens: int = Field(20000, ge=100, le=10_000_000, description="Estimated token budget")

    @model_validator(mode="after")
    def _consistent(self) -> "TerminationLimits":
        if self.max_turns_per_agent > self.max_total_steps:
            raise ValueError("max_turns_per_agent cannot exceed max_total_steps")
        if self.tool_timeout_seconds > self.max_wall_clock_seconds:
            raise ValueError("tool_timeout_seconds cannot exceed max_wall_clock_seconds")
        return self

    def with_overrides(self, overrides: dict[str, Any] | None) -> "TerminationLimits":
        if not overrides:
            return self
        data = self.model_dump()
        data.update(overrides)
        if "max_turns_per_agent" not in overrides:
            data["max_turns_per_agent"] = min(data["max_turns_per_agent"], data["max_total_steps"])
        if "tool_timeout_seconds" not in overrides:
            data["tool_timeout_seconds"] = min(data["tool_timeout_seconds"], data["max_wall_clock_seconds"])
        return TerminationLimits.model_validate(data)


class AppSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    limits: TerminationLimits = Field(default_factory=TerminationLimits)
    approval_timeout_seconds: float = Field(3600.0, gt=0, le=86400)
    allow_reversible_auto: bool = True
    tool_risk_overrides: dict[str, RiskLevel] = Field(default_factory=dict)
    drift_threshold: float = Field(0.45, gt=0, le=1)
    retrieval_confidence_floor: float = Field(0.2, ge=0, le=1)
    demo_step_delay_ms: int = Field(250, ge=0, le=5000)
    operator_name: str = Field("demo-operator", min_length=1, max_length=64)


def load_default_settings(path: Path | None = None) -> AppSettings:
    path = path or DEFAULT_CONFIG_PATH
    if path.exists():
        return AppSettings.model_validate(json.loads(path.read_text(encoding="utf-8")))
    return AppSettings()
