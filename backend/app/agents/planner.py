"""PlannerAgent: decomposes the user task into bounded research queries and actions."""
from __future__ import annotations

from app.agents.base import AgentDecision, BaseAgent
from app.orchestration.state import Plan, RunContext, RunState


class PlannerAgent(BaseAgent):
    agent_id = "planner"
    role = "Planner"
    description = "Decomposes the task into bounded research queries and explicit actions."

    def act(self, state: RunState, ctx: RunContext) -> AgentDecision:
        if ctx.profile.planner_mode == "pingpong":
            revision = state.scratch.get("plan_revision", 0) + 1
            return AgentDecision(
                kind="HANDOFF", handoff_to="researcher", payload={"plan_revision": revision},
                summary=f"Plan revision {revision}: scope still unclear, asking researcher to re-check (simulated misbehaviour)",
                est_tokens=self._tokens(ctx, "revise plan", revision),
            )
        if state.plan is None:
            plan = self.provider.plan(ctx.task_text)
            return AgentDecision(
                kind="HANDOFF", handoff_to="researcher", payload={"plan": plan.model_dump()},
                summary=f"Planned {len(plan.queries)} research quer{'y' if len(plan.queries) == 1 else 'ies'} "
                        f"and {len(plan.actions)} action(s)"
                        + (": " + ", ".join(a.tool_name for a in plan.actions) if plan.actions else ""),
                est_tokens=self._tokens(ctx, ctx.task_text, plan.model_dump()),
            )
        return AgentDecision(kind="HANDOFF", handoff_to="executor", summary="Plan already exists; handing to executor",
                             est_tokens=self._tokens(ctx, "handoff"))

    def observe(self, state, ctx, decision, result) -> None:
        if "plan" in decision.payload:
            state.plan = Plan.model_validate(decision.payload["plan"])
        if "plan_revision" in decision.payload:
            state.scratch["plan_revision"] = decision.payload["plan_revision"]
