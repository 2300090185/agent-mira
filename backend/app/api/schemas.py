"""Request bodies for the REST API."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.config import AppSettings


class TaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=4000)
    title: str | None = Field(None, max_length=120)
    scenario: str | None = Field(None, max_length=64)
    run_immediately: bool = False


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario: str | None = Field(None, max_length=64)


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    actor: str | None = Field(None, max_length=64)
    reason: str = Field("", max_length=500)


class EditApproveRequest(DecisionRequest):
    args: dict[str, Any]


class RetryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    strategy: Literal["recovery", "same"] = "recovery"


class EvaluationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    repetitions: int = Field(3, ge=1, le=20)


class SettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    settings: AppSettings
    actor: str = Field("demo-operator", min_length=1, max_length=64)
