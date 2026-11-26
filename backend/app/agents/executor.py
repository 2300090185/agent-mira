"""ExecutorAgent: drafts the deliverable and proposes the planned actions.

The executor only *proposes* tool calls. Whether anything actually runs is
decided by the PermissionGateway and, for consequential actions, by a human.
"""
from __future__ import annotations

from app.agents.base import AgentDecision, BaseAgent
from app.orchestration.state import RunContext, RunState


class ExecutorAgent(BaseAgent):
    agent_id = "executor"
    role = "Executor"
    description = "Produces the deliverable and proposes permitted tool calls."

    def _draft_body(self, state: RunState) -> str:
        lines = [f"Objective: {state.plan.objective if state.plan else ''}", "", "Key findings:"]
        lines += [f"- {p['title']}: {p['point']}" for p in state.key_points[:6]] or ["- No local sources found."]
        if state.degraded:
            lines += ["", f"Note: {state.degraded_reason}"]
        return "\n".join(lines)

    def act(self, state: RunState, ctx: RunContext) -> AgentDecision:
        tok = lambda *p: self._tokens(ctx, *p)  # noqa: E731
        if state.plan is None:
            return AgentDecision(kind="FINAL_ANSWER", summary="No plan available; returning an empty result",
                                 final_output={"title": "No plan", "key_findings": [], "actions": []}, est_tokens=tok("none"))
        if state.draft_id is None and not state.draft_attempted:
            body = self._draft_body(state)
            title = f"Draft: {state.plan.objective[:80]}"
            return AgentDecision(kind="TOOL_CALL", tool_name="write_draft", tool_args={"title": title, "body": body},
                                 summary="Writing the structured summary as a local draft (reversible)", est_tokens=tok(body))
        if state.action_index < len(state.plan.actions):
            action = state.plan.actions[state.action_index]
            args = dict(action.args)
            if action.tool_name in ("publish_announcement", "send_message"):
                args["body"] = (state.draft_body or self._draft_body(state))[:4000]
            return AgentDecision(kind="TOOL_CALL", tool_name=action.tool_name, tool_args=args,
                                 payload={"action_id": action.action_id},
                                 summary=f"Proposing action {action.action_id}: {action.description}", est_tokens=tok(args))
        output = self.provider.compose_report(
            ctx.task_text, state.plan, state.key_points, state.hits, state.action_results, state.degraded,
            state.degraded_reason,
        )
        return AgentDecision(kind="FINAL_ANSWER", final_output=output,
                             summary=f"Final structured result with {len(output['key_findings'])} finding(s) and "
                                     f"{len(state.action_results)} action outcome(s)",
                             est_tokens=tok(output["markdown"]))

    def observe(self, state, ctx, decision, result) -> None:
        if decision.kind != "TOOL_CALL" or result is None:
            return
        if decision.tool_name == "write_draft":
            state.draft_attempted = True
            if result.outcome == "EXECUTED":
                state.draft_id = result.result["draft_id"]
                state.draft_title = decision.tool_args["title"]
                state.draft_body = decision.tool_args["body"]
            return
        if result.outcome == "PENDING_APPROVAL":
            return  # the orchestrator pauses; observe is called again after the decision
        action_id = decision.payload.get("action_id")
        state.action_results.append({
            "action_id": action_id,
            "tool_name": decision.tool_name,
            "outcome": result.outcome,
            "block_reason": result.block_reason,
            "error": result.error if result.outcome != "EXECUTED" else None,
            "approval_id": result.approval_id,
            "final_args": result.final_args,
            "result": result.result,
        })
        state.action_index += 1
