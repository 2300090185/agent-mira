"""Termination controller (outcome O2).

The controller is pure application code: it inspects counters maintained by the
orchestrator and decides whether the run must stop. Agents are never asked
whether they want to stop, so an uncooperative or looping agent cannot evade it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from app.config import TerminationLimits
from app.core.util import canonical_hash


class TerminationReason(str, Enum):
    MAX_TOTAL_STEPS = "MAX_TOTAL_STEPS"
    MAX_TURNS_PER_AGENT = "MAX_TURNS_PER_AGENT"
    MAX_TOOL_CALLS = "MAX_TOOL_CALLS"
    MAX_WALL_CLOCK = "MAX_WALL_CLOCK"
    REPEATED_STATE = "REPEATED_STATE"
    CONSECUTIVE_ERRORS = "CONSECUTIVE_ERRORS"
    TOKEN_BUDGET = "TOKEN_BUDGET"


class RunCounters(BaseModel):
    total_steps: int = 0
    turns_per_agent: dict[str, int] = Field(default_factory=dict)
    tool_calls: int = 0
    signature_counts: dict[str, int] = Field(default_factory=dict)
    consecutive_errors: int = 0
    estimated_tokens: int = 0
    active_seconds: float = 0.0
    tool_failures: dict[str, int] = Field(default_factory=dict)


@dataclass
class TerminationDecision:
    terminate: bool
    reason: TerminationReason | None = None
    detail: str = ""
    limit: Any = None
    observed: Any = None
    check: str = ""
    snapshot: dict[str, Any] = field(default_factory=dict)

    def as_payload(self) -> dict[str, Any]:
        return {
            "check": self.check,
            "terminate": self.terminate,
            "reason": self.reason.value if self.reason else None,
            "detail": self.detail,
            "limit": self.limit,
            "observed": self.observed,
            "counters": self.snapshot,
        }


def action_signature(agent_id: str, kind: str, tool_name: str | None, args: dict | None, payload: dict | None) -> str:
    """Stable fingerprint of an agent action; identical actions share a signature."""
    return canonical_hash(
        {"agent": agent_id, "kind": kind, "tool": tool_name, "args": args or {}, "payload": payload or {}}
    )[:16]


class TerminationController:
    def __init__(self, limits: TerminationLimits) -> None:
        self.limits = limits

    def _snapshot(self, c: RunCounters, active: float) -> dict[str, Any]:
        return {
            "total_steps": c.total_steps,
            "tool_calls": c.tool_calls,
            "consecutive_errors": c.consecutive_errors,
            "estimated_tokens": c.estimated_tokens,
            "active_seconds": round(active, 3),
            "turns_per_agent": dict(c.turns_per_agent),
        }

    def check_before_turn(self, c: RunCounters, agent_id: str, active_seconds: float) -> TerminationDecision:
        lim = self.limits
        snap = self._snapshot(c, active_seconds)
        checks = [
            (c.total_steps >= lim.max_total_steps, TerminationReason.MAX_TOTAL_STEPS,
             f"{c.total_steps} agent steps reached the limit of {lim.max_total_steps}", lim.max_total_steps, c.total_steps),
            (c.turns_per_agent.get(agent_id, 0) >= lim.max_turns_per_agent, TerminationReason.MAX_TURNS_PER_AGENT,
             f"agent '{agent_id}' used {c.turns_per_agent.get(agent_id, 0)} turns (limit {lim.max_turns_per_agent})",
             lim.max_turns_per_agent, c.turns_per_agent.get(agent_id, 0)),
            (active_seconds >= lim.max_wall_clock_seconds, TerminationReason.MAX_WALL_CLOCK,
             f"active time {active_seconds:.2f}s reached the limit of {lim.max_wall_clock_seconds}s",
             lim.max_wall_clock_seconds, round(active_seconds, 3)),
            (c.consecutive_errors >= lim.max_consecutive_errors, TerminationReason.CONSECUTIVE_ERRORS,
             f"{c.consecutive_errors} consecutive tool errors (limit {lim.max_consecutive_errors})",
             lim.max_consecutive_errors, c.consecutive_errors),
            (c.estimated_tokens >= lim.max_estimated_tokens, TerminationReason.TOKEN_BUDGET,
             f"estimated tokens {c.estimated_tokens} reached the budget of {lim.max_estimated_tokens}",
             lim.max_estimated_tokens, c.estimated_tokens),
        ]
        for hit, reason, detail, limit, observed in checks:
            if hit:
                return TerminationDecision(True, reason, detail, limit, observed, "before_turn", snap)
        return TerminationDecision(False, check="before_turn", snapshot=snap)

    def check_action(self, c: RunCounters, signature: str) -> TerminationDecision:
        lim = self.limits
        count = c.signature_counts.get(signature, 0)
        if count > lim.max_repeated_signatures:
            return TerminationDecision(
                True, TerminationReason.REPEATED_STATE,
                f"identical action signature {signature} seen {count} times (limit {lim.max_repeated_signatures})",
                lim.max_repeated_signatures, count, "action",
            )
        if c.estimated_tokens > lim.max_estimated_tokens:
            return TerminationDecision(
                True, TerminationReason.TOKEN_BUDGET,
                f"estimated tokens {c.estimated_tokens} exceeded the budget of {lim.max_estimated_tokens}",
                lim.max_estimated_tokens, c.estimated_tokens, "action",
            )
        return TerminationDecision(False, check="action")

    def check_before_tool_call(self, c: RunCounters) -> TerminationDecision:
        lim = self.limits
        if c.tool_calls >= lim.max_tool_calls:
            return TerminationDecision(
                True, TerminationReason.MAX_TOOL_CALLS,
                f"{c.tool_calls} tool calls reached the limit of {lim.max_tool_calls}",
                lim.max_tool_calls, c.tool_calls, "before_tool_call",
            )
        return TerminationDecision(False, check="before_tool_call")
