"""Common agent contract."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, Field

from app.core.util import dumps, estimate_tokens
from app.termination.controller import action_signature

if TYPE_CHECKING:  # pragma: no cover
    from app.agents.provider import AgentProvider
    from app.orchestration.state import RunContext, RunState
    from app.tools.gateway import GatewayResult


class AgentDecision(BaseModel):
    """What an agent wants to do next. ``summary`` is a concise, auditable rationale
    (never hidden chain-of-thought)."""

    kind: Literal["TOOL_CALL", "HANDOFF", "FINAL_ANSWER"]
    summary: str
    tool_name: str | None = None
    tool_args: dict[str, Any] | None = None
    handoff_to: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    final_output: dict[str, Any] | None = None
    est_tokens: int = 0

    def signature(self, agent_id: str) -> str:
        return action_signature(agent_id, self.kind, self.tool_name, self.tool_args, self.payload)


class BaseAgent(ABC):
    agent_id: str = "agent"
    role: str = ""
    description: str = ""

    def __init__(self, provider: "AgentProvider") -> None:
        self.provider = provider

    @abstractmethod
    def act(self, state: "RunState", ctx: "RunContext") -> AgentDecision:
        """Propose the next action given the shared run state."""

    def observe(self, state: "RunState", ctx: "RunContext", decision: AgentDecision,
                result: "GatewayResult | None") -> None:
        """Update shared state with the outcome of the decision."""

    def _tokens(self, ctx: "RunContext", *parts: Any) -> int:
        text = " ".join(p if isinstance(p, str) else dumps(p) for p in parts)
        return estimate_tokens(text) * ctx.profile.verbosity_multiplier

    def describe(self) -> dict[str, str]:
        return {"agent_id": self.agent_id, "role": self.role, "description": self.description}
