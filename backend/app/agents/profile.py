"""Behaviour profiles: controlled fault injection for the simulated agents and tools.

A profile describes the *environment and agent misbehaviour* for a run (for
example "the researcher keeps repeating the same search" or "the external
report service is slow"). It never contains expected results, so evaluation
oracles stay independent of the system under test.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ResearcherMode = Literal[
    "normal",
    "repeat_same_query",
    "endless_new_queries",
    "naive_retry_flaky",
    "timeout_then_degrade",
    "slow_reports",
]


class BehaviourProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = "normal"
    planner_mode: Literal["normal", "pingpong"] = "normal"
    researcher_mode: ResearcherMode = "normal"
    slow_tool_delay_seconds: float = Field(0.0, ge=0, le=30)
    flaky_tool_fails: bool = False
    verbosity_multiplier: int = Field(1, ge=1, le=1000)
