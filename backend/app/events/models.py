"""Typed event contract (schema version 1.0)."""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class EventType(str, Enum):
    RUN_CREATED = "RUN_CREATED"
    TASK_VALIDATED = "TASK_VALIDATED"
    RUN_STARTED = "RUN_STARTED"
    DRIFT_CHECK = "DRIFT_CHECK"
    TERMINATION_CHECK = "TERMINATION_CHECK"
    AGENT_TURN_STARTED = "AGENT_TURN_STARTED"
    AGENT_DECISION = "AGENT_DECISION"
    PLAN_CREATED = "PLAN_CREATED"
    HANDOFF = "HANDOFF"
    TOOL_CALL_REQUESTED = "TOOL_CALL_REQUESTED"
    TOOL_CALL_COMPLETED = "TOOL_CALL_COMPLETED"
    TOOL_CALL_FAILED = "TOOL_CALL_FAILED"
    TOOL_CALL_BLOCKED = "TOOL_CALL_BLOCKED"
    APPROVAL_REQUESTED = "APPROVAL_REQUESTED"
    APPROVAL_DECIDED = "APPROVAL_DECIDED"
    APPROVAL_EXPIRED = "APPROVAL_EXPIRED"
    RUN_PAUSED = "RUN_PAUSED"
    RUN_RESUMED = "RUN_RESUMED"
    DEGRADED_MODE_ENTERED = "DEGRADED_MODE_ENTERED"
    TERMINATION_TRIGGERED = "TERMINATION_TRIGGERED"
    OPERATOR_NOTIFIED = "OPERATOR_NOTIFIED"
    AUDIT_VERIFIED = "AUDIT_VERIFIED"
    RECOVERY_RECORDED = "RECOVERY_RECORDED"
    RUN_COMPLETED = "RUN_COMPLETED"
    RUN_TERMINATED = "RUN_TERMINATED"
    RUN_FAILED = "RUN_FAILED"


TERMINAL_EVENT_TYPES = {EventType.RUN_COMPLETED, EventType.RUN_TERMINATED, EventType.RUN_FAILED}
EVENT_STATUSES = ("OK", "PENDING", "WARN", "ERROR", "BLOCKED")


class Event(BaseModel):
    """Immutable event record. ``hash`` covers every other field (see EventStore)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: str = Field(min_length=5)
    event_type: EventType
    schema_version: Literal["1.0"] = "1.0"
    task_id: str = Field(min_length=3)
    run_id: str = Field(min_length=3)
    agent_id: str | None = None
    timestamp: str
    sequence: int = Field(ge=1)
    correlation_id: str = Field(min_length=3)
    causation_id: str | None = None
    status: Literal["OK", "PENDING", "WARN", "ERROR", "BLOCKED"] = "OK"
    payload: dict[str, Any] = Field(default_factory=dict)
    prev_hash: str = Field(min_length=7)
    hash: str = Field(min_length=64, max_length=64)

    @field_validator("timestamp")
    @classmethod
    def _iso_timestamp(cls, value: str) -> str:
        datetime.fromisoformat(value)
        return value

    def hash_body(self) -> dict[str, Any]:
        body = self.model_dump(mode="json")
        body.pop("hash")
        return body
