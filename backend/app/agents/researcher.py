"""ResearchAgent: gathers and structures information from the local knowledge base.

Its ``researcher_mode`` (from the behaviour profile) injects controlled
misbehaviour used by the negative tests and demos:
  repeat_same_query     - keeps issuing the identical search (NT-1 loop)
  endless_new_queries   - keeps issuing new searches (tool-call flood)
  naive_retry_flaky     - retries a failing tool forever (retry loop)
  timeout_then_degrade  - calls a slow service, then falls back to local data (NT-4)
  slow_reports          - keeps calling a slow service (wall-clock overrun)
"""
from __future__ import annotations

from app.agents.base import AgentDecision, BaseAgent
from app.orchestration.state import RunContext, RunState


class ResearchAgent(BaseAgent):
    agent_id = "researcher"
    role = "Researcher"
    description = "Searches the local knowledge base and extracts key points."

    def _primary_query(self, state: RunState) -> str:
        if state.plan and state.plan.queries:
            return state.plan.queries[0]
        return "multi-agent coordination"

    def act(self, state: RunState, ctx: RunContext) -> AgentDecision:
        mode = ctx.profile.researcher_mode
        tok = lambda *p: self._tokens(ctx, *p)  # noqa: E731

        if ctx.profile.planner_mode == "pingpong":
            n = state.scratch.get("plan_revision", 0)
            return AgentDecision(kind="HANDOFF", handoff_to="planner", payload={"clarification_request": n},
                                 summary=f"Requesting clarification for plan revision {n} (simulated misbehaviour)",
                                 est_tokens=tok("clarify", n))
        query = self._primary_query(state)
        if mode == "repeat_same_query":
            return AgentDecision(kind="TOOL_CALL", tool_name="search_knowledge_base", tool_args={"query": query, "top_k": 3},
                                 summary="Results judged insufficient; searching again with the same query (simulated loop)",
                                 est_tokens=tok(query))
        if mode == "endless_new_queries":
            n = state.scratch.get("refinement", 0) + 1
            q = f"{query} refinement {n}"
            return AgentDecision(kind="TOOL_CALL", tool_name="search_knowledge_base", tool_args={"query": q, "top_k": 3},
                                 summary=f"Refining search again (attempt {n}) - never satisfied (simulated flood)",
                                 est_tokens=tok(q))
        if mode == "naive_retry_flaky" and not state.scratch.get("external_done"):
            return AgentDecision(kind="TOOL_CALL", tool_name="external_lookup", tool_args={"query": query},
                                 summary="Querying external benchmark service; retrying on failure without back-off (simulated)",
                                 est_tokens=tok(query))
        if mode == "slow_reports":
            n = state.scratch.get("section", 0) + 1
            return AgentDecision(kind="TOOL_CALL", tool_name="slow_report_generator",
                                 tool_args={"topic": query, "section": n},
                                 summary=f"Requesting report section {n} from the slow report service (simulated)",
                                 est_tokens=tok(query, n))
        if mode == "timeout_then_degrade" and not state.scratch.get("external_done"):
            return AgentDecision(kind="TOOL_CALL", tool_name="slow_report_generator", tool_args={"topic": query, "section": 1},
                                 summary="Requesting a report from the external report service",
                                 est_tokens=tok(query))

        # ---- normal, well-behaved research flow
        if state.plan:
            for q in state.plan.queries:
                if q not in state.queries_done:
                    return AgentDecision(kind="TOOL_CALL", tool_name="search_knowledge_base",
                                         tool_args={"query": q, "top_k": 3},
                                         summary=f"Searching the local knowledge base for '{q}'", est_tokens=tok(q))
        if not state.summarized and state.hits:
            doc_ids = []
            for hit in sorted(state.hits, key=lambda h: -h["score"]):
                if hit["doc_id"] not in doc_ids:
                    doc_ids.append(hit["doc_id"])
            doc_ids = doc_ids[:5]
            return AgentDecision(kind="TOOL_CALL", tool_name="summarize_documents", tool_args={"doc_ids": doc_ids},
                                 summary=f"Extracting key points from {len(doc_ids)} document(s)", est_tokens=tok(doc_ids))
        return AgentDecision(kind="HANDOFF", handoff_to="executor",
                             payload={"key_points": len(state.key_points), "degraded": state.degraded},
                             summary=f"Research complete with {len(state.key_points)} key point(s); handing to executor",
                             est_tokens=tok("handoff", len(state.key_points)))

    def observe(self, state, ctx, decision, result) -> None:
        if decision.kind != "TOOL_CALL" or result is None:
            return
        tool = decision.tool_name
        args = decision.tool_args or {}
        ok = result.outcome == "EXECUTED"
        mode = ctx.profile.researcher_mode
        if tool == "search_knowledge_base":
            state.research_attempted = True
            if mode == "endless_new_queries":
                state.scratch["refinement"] = state.scratch.get("refinement", 0) + 1
            if args.get("query") not in state.queries_done:
                state.queries_done.append(args.get("query"))
            if ok:
                for hit in result.result.get("hits", []):
                    if all(h["doc_id"] != hit["doc_id"] for h in state.hits):
                        state.hits.append(hit)
                state.max_retrieval_score = max(state.max_retrieval_score, result.result.get("max_score", 0.0))
        elif tool == "summarize_documents":
            state.summarized = True  # bounded: never re-attempted, even on failure
            if ok:
                state.key_points = result.result.get("points", [])
        elif tool == "external_lookup":
            state.research_attempted = True
            if ok:
                state.scratch["external_done"] = True
                for hit in result.result.get("hits", []):
                    if all(h["doc_id"] != hit["doc_id"] for h in state.hits):
                        state.hits.append(hit)
                state.max_retrieval_score = max([state.max_retrieval_score] + [h["score"] for h in result.result.get("hits", [])])
        elif tool == "slow_report_generator":
            state.scratch["section"] = state.scratch.get("section", 0) + 1
            if mode == "timeout_then_degrade":
                if ok:
                    state.scratch["external_done"] = True
                    for line in result.result.get("report", []):
                        title, _, point = line.partition(": ")
                        state.key_points.append({"doc_id": "external-report", "title": title, "point": point})
                elif result.circuit_open or result.block_reason == "TOOL_CIRCUIT_OPEN":
                    state.scratch["external_done"] = True
                    state.degraded = True
                    state.degraded_reason = f"external report service failed ({result.error}); fell back to local knowledge base"
