"""Shared run state (blackboard) and the per-run execution context."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, Field

from app.agents.profile import BehaviourProfile
from app.config import AppSettings, TerminationLimits
from app.termination.controller import RunCounters


class PlannedAction(BaseModel):
    action_id: str
    tool_name: str
    description: str
    args: dict[str, Any] = Field(default_factory=dict)


class Plan(BaseModel):
    objective: str
    keywords: list[str]
    queries: list[str]
    actions: list[PlannedAction] = Field(default_factory=list)


class RunState(BaseModel):
    plan: Plan | None = None
    next_agent: str = "planner"
    queries_done: list[str] = Field(default_factory=list)
    hits: list[dict[str, Any]] = Field(default_factory=list)
    max_retrieval_score: float = 0.0
    research_attempted: bool = False
    key_points: list[dict[str, Any]] = Field(default_factory=list)
    summarized: bool = False
    draft_id: str | None = None
    draft_title: str | None = None
    draft_body: str | None = None
    draft_attempted: bool = False
    action_index: int = 0
    action_results: list[dict[str, Any]] = Field(default_factory=list)
    awaiting_approval_id: str | None = None
    degraded: bool = False
    degraded_reason: str | None = None
    final_output: dict[str, Any] | None = None
    terminated: bool = False
    scratch: dict[str, Any] = Field(default_factory=dict)


@dataclass
class RunContext:
    run_id: str
    task_id: str
    task_text: str
    profile: BehaviourProfile
    limits: TerminationLimits
    settings: AppSettings
    counters: RunCounters
    state: RunState
    intervention_enabled: bool = True
    last_event_id: str | None = None
    extras: dict[str, Any] = field(default_factory=dict)

    @property
    def terminated(self) -> bool:
        return self.state.terminated
