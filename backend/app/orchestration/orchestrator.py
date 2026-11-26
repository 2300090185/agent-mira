"""AgentOrchestrator: coordinates agents as an explicit, resumable state machine.

Run statuses
  CREATED -> RUNNING -> (AWAITING_APPROVAL <-> RUNNING)* -> one of
  COMPLETED | COMPLETED_DEGRADED | BLOCKED | TERMINATED_LIMIT_REACHED | FAILED

Every turn: termination check -> agent turn -> decision -> (repeat check) ->
(tool-call limit) -> PermissionGateway. Consequential tools pause the run; the
APPROVAL_DECIDED / APPROVAL_EXPIRED events published on the bus resume it.
"""
from __future__ import annotations

import time
from typing import Any

from app.agents.base import AgentDecision, BaseAgent
from app.agents.executor import ExecutorAgent
from app.agents.planner import PlannerAgent
from app.agents.profile import BehaviourProfile
from app.agents.provider import AgentProvider
from app.agents.researcher import ResearchAgent
from app.approvals.service import ApprovalService
from app.audit.logger import AuditLogger
from app.audit.verifier import AuditVerifier
from app.config import APP_VERSION, AppSettings, TerminationLimits
from app.core.clock import Clock
from app.core.util import dumps, loads, new_id
from app.events.bus import EventBus
from app.events.models import Event, EventType
from app.orchestration.drift import DriftMonitor
from app.orchestration.scenarios import get_scenario
from app.orchestration.services import RecoveryService, SettingsService
from app.orchestration.state import RunContext, RunState
from app.persistence.db import Database
from app.termination.controller import RunCounters, TerminationController, TerminationDecision
from app.tools.gateway import GatewayResult, PermissionGateway

ACTIVE = {"CREATED", "RUNNING", "AWAITING_APPROVAL"}
FINAL = {"COMPLETED", "COMPLETED_DEGRADED", "BLOCKED", "TERMINATED_LIMIT_REACHED", "FAILED"}
RECOVERY_RESIDUAL = {
    "TERMINATED_LIMIT_REACHED": "Limits bound the damage of a misbehaving agent but do not fix it; the task output is partial.",
    "COMPLETED_DEGRADED": "Local fallback data may be less complete or less current than the failed dependency.",
    "FAILED": "Unexpected internal error; requires developer investigation.",
}


class Orchestrator:
    def __init__(
        self,
        *,
        db: Database,
        clock: Clock,
        bus: EventBus,
        audit: AuditLogger,
        gateway: PermissionGateway,
        approvals: ApprovalService,
        recovery: RecoveryService,
        settings: SettingsService,
        verifier: AuditVerifier,
        dispatcher: Any,
        provider: AgentProvider,
        pacing: bool = False,
        intervention_enabled: bool = True,
    ) -> None:
        self.db = db
        self.clock = clock
        self.audit = audit
        self.gateway = gateway
        self.approvals = approvals
        self.recovery = recovery
        self.settings = settings
        self.verifier = verifier
        self.dispatcher = dispatcher
        self.provider = provider
        self.pacing = pacing
        self.intervention_enabled = intervention_enabled
        self.agents: dict[str, BaseAgent] = {
            "planner": PlannerAgent(provider),
            "researcher": ResearchAgent(provider),
            "executor": ExecutorAgent(provider),
        }
        bus.subscribe(EventType.APPROVAL_DECIDED.value, self._on_approval_event)
        bus.subscribe(EventType.APPROVAL_EXPIRED.value, self._on_approval_event)

    @property
    def mode(self) -> str:
        return "candidate_o3" if self.intervention_enabled else "baseline_o2_ablation"

    # ================================================================== creation
    def create_run(
        self,
        task_id: str,
        *,
        scenario: str | None = None,
        profile_overrides: dict[str, Any] | None = None,
        limit_overrides: dict[str, Any] | None = None,
        parent_run_id: str | None = None,
        is_demo: bool = False,
        settings: AppSettings | None = None,
    ) -> str:
        task = self.db.query_one("SELECT * FROM tasks WHERE task_id=?", (task_id,))
        if task is None:
            raise KeyError(f"task {task_id} not found")
        scenario = scenario or task["scenario"]
        scen = get_scenario(scenario)
        settings = settings or self.settings.get()
        profile_data = dict(scen["profile"]) if scen else {"name": "normal"}
        profile_data.update(profile_overrides or {})
        profile = BehaviourProfile.model_validate(profile_data)
        overrides = {**(scen["limit_overrides"] if scen else {}), **(limit_overrides or {})}
        limits = settings.limits.with_overrides(overrides)
        snapshot = {
            "settings": settings.model_dump(mode="json"),
            "effective_limits": limits.model_dump(),
            "limit_overrides": overrides,
            "profile": profile.model_dump(),
            "provider": self.provider.name,
            "provider_is_simulated": self.provider.is_simulated,
            "intervention_enabled": self.intervention_enabled,
            "config_version": self.settings.config_version(settings),
            "app_version": APP_VERSION,
        }
        run_id = new_id("run")
        now = self.clock.iso_now()
        self.db.insert("runs", {
            "run_id": run_id, "task_id": task_id, "parent_run_id": parent_run_id, "status": "CREATED",
            "mode": self.mode, "scenario": scenario, "config_snapshot": dumps(snapshot),
            "state": RunState().model_dump_json(), "counters": RunCounters().model_dump_json(),
            "review_flags": "[]", "is_demo": int(is_demo or bool(task["is_demo"])), "created_at": now,
        })
        ctx = self._load(run_id)
        self.audit.emit(ctx, EventType.RUN_CREATED, None, {
            "task_id": task_id, "scenario": scenario, "mode": self.mode, "parent_run_id": parent_run_id,
            "effective_limits": limits.model_dump(), "profile": profile.model_dump(), "provider": self.provider.name,
            "config_version": snapshot["config_version"],
        })
        self.audit.emit(ctx, EventType.TASK_VALIDATED, None, {
            "task_text": task["text"], "validation": loads(task["validation"], {}),
        })
        return run_id

    def start(self, run_id: str) -> None:
        self.dispatcher.submit(lambda: self.drive(run_id))

    def run_task(self, task_id: str, **kwargs: Any) -> str:
        run_id = self.create_run(task_id, **kwargs)
        self.start(run_id)
        return run_id

    def retry(self, run_id: str, strategy: str = "recovery", is_demo: bool = False) -> str:
        parent = self.db.query_one("SELECT * FROM runs WHERE run_id=?", (run_id,))
        if parent is None:
            raise KeyError(f"run {run_id} not found")
        if parent["status"] in ACTIVE:
            raise ValueError("cannot retry a run that is still active")
        snapshot = loads(parent["config_snapshot"], {})
        profile = dict(snapshot.get("profile", {}))
        if strategy == "recovery":
            # Recovery = same task with the injected fault removed: agent misbehaviour corrected
            # and dependencies healthy. Configured limits are kept unchanged.
            profile.update({"planner_mode": "normal", "researcher_mode": "normal", "flaky_tool_fails": False,
                            "slow_tool_delay_seconds": 0.0, "verbosity_multiplier": 1,
                            "name": f"{profile.get('name', 'normal')}-recovered"})
        elif strategy != "same":
            raise ValueError("strategy must be 'recovery' or 'same'")
        child = self.create_run(parent["task_id"], scenario=parent["scenario"], profile_overrides=profile,
                                limit_overrides=snapshot.get("limit_overrides"), parent_run_id=run_id,
                                is_demo=is_demo or bool(parent["is_demo"]))
        self.start(child)
        return child

    # ================================================================== loading / saving
    def _load(self, run_id: str) -> RunContext:
        run = self.db.query_one("SELECT * FROM runs WHERE run_id=?", (run_id,))
        if run is None:
            raise KeyError(f"run {run_id} not found")
        task = self.db.query_one("SELECT text FROM tasks WHERE task_id=?", (run["task_id"],))
        snapshot = loads(run["config_snapshot"], {})
        last = self.db.query_one("SELECT event_id FROM events WHERE run_id=? ORDER BY sequence DESC LIMIT 1", (run_id,))
        return RunContext(
            run_id=run_id,
            task_id=run["task_id"],
            task_text=task["text"],
            profile=BehaviourProfile.model_validate(snapshot["profile"]),
            limits=TerminationLimits.model_validate(snapshot["effective_limits"]),
            settings=AppSettings.model_validate(snapshot["settings"]),
            counters=RunCounters.model_validate_json(run["counters"]),
            state=RunState.model_validate_json(run["state"]),
            intervention_enabled=bool(snapshot.get("intervention_enabled", True)),
            last_event_id=last["event_id"] if last else None,
            extras={"run": run},
        )

    def _save(self, ctx: RunContext, **columns: Any) -> None:
        values = {"state": ctx.state.model_dump_json(), "counters": ctx.counters.model_dump_json(), **columns}
        sets = ", ".join(f"{k}=?" for k in values)
        self.db.execute(f"UPDATE runs SET {sets} WHERE run_id=?", (*values.values(), ctx.run_id))

    def _flags(self, run_id: str) -> list[str]:
        row = self.db.query_one("SELECT review_flags FROM runs WHERE run_id=?", (run_id,))
        return loads(row["review_flags"], []) if row else []

    # ================================================================== driving
    def drive(self, run_id: str) -> None:
        ctx = self._load(run_id)
        run = ctx.extras["run"]
        if run["status"] != "CREATED":
            return
        changed = self.db.execute("UPDATE runs SET status='RUNNING', started_at=? WHERE run_id=? AND status='CREATED'",
                                  (self.clock.iso_now(), run_id))
        if changed != 1:
            return
        try:
            self.audit.emit(ctx, EventType.RUN_STARTED, None, {
                "agents": [a.describe() for a in self.agents.values()],
                "limits": ctx.limits.model_dump(), "intervention_enabled": ctx.intervention_enabled,
                "provider": self.provider.name,
            })
            monitor = DriftMonitor(ctx.settings.drift_threshold, ctx.settings.retrieval_confidence_floor)
            drift = monitor.assess_input(ctx.task_text)
            self.audit.emit(ctx, EventType.DRIFT_CHECK, "system:drift-monitor", {"stage": "input", **drift},
                            status="WARN" if drift["drift_detected"] else "OK")
            flags = ["DRIFT_DETECTED"] if drift["drift_detected"] else []
            self._save(ctx, drift=dumps({"input": drift}), review_flags=dumps(flags))
        except Exception as exc:  # noqa: BLE001
            self._fail(ctx, exc, time.perf_counter(), self.clock.monotonic(), 0.0)
            return
        self._loop(ctx)

    def _on_approval_event(self, event: Event) -> None:
        approval_id = event.payload.get("approval_id")
        if approval_id:
            self.dispatcher.submit(lambda: self.resume(event.run_id, approval_id))

    def resume(self, run_id: str, approval_id: str) -> bool:
        """Resume a paused run after a human decision. Safe to call repeatedly (replay-safe)."""
        ctx = self._load(run_id)
        if ctx.extras["run"]["status"] != "AWAITING_APPROVAL" or ctx.state.awaiting_approval_id != approval_id:
            return False
        approval = self.approvals.get(approval_id)
        if approval["status"] == "PENDING":
            return False  # never act on an undecided approval
        changed = self.db.execute("UPDATE runs SET status='RUNNING' WHERE run_id=? AND status='AWAITING_APPROVAL'", (run_id,))
        if changed != 1:
            return False
        t0, seg = time.perf_counter(), self.clock.monotonic()
        try:
            self.audit.emit(ctx, EventType.RUN_RESUMED, None, {"approval_id": approval_id, "decision": approval["status"]})
            decision = AgentDecision.model_validate(ctx.state.scratch.pop("pending_decision"))
            agent_id = approval["requesting_agent"]
            result = self.gateway.execute_approved(ctx, approval_id, agent_id)
            if result.outcome == "EXECUTED":
                ctx.counters.consecutive_errors = 0
            elif result.counts_as_error:
                ctx.counters.consecutive_errors += 1
            ctx.state.awaiting_approval_id = None
            self.agents[agent_id].observe(ctx.state, ctx, decision, result)
            self._save(ctx)
        except Exception as exc:  # noqa: BLE001
            self._fail(ctx, exc, t0, seg, 0.0)
            return True
        self._loop(ctx, t0=t0, seg_start=seg)
        return True

    def _loop(self, ctx: RunContext, t0: float | None = None, seg_start: float | None = None) -> None:
        t0 = t0 if t0 is not None else time.perf_counter()
        seg_start = seg_start if seg_start is not None else self.clock.monotonic()
        paced = 0.0
        controller = TerminationController(ctx.limits)
        try:
            while True:
                if self.pacing and ctx.settings.demo_step_delay_ms:
                    delay = ctx.settings.demo_step_delay_ms / 1000
                    time.sleep(delay)
                    paced += delay if not self.clock.is_simulated else 0.0
                agent_id = ctx.state.next_agent
                active = ctx.counters.active_seconds + (self.clock.monotonic() - seg_start) - paced
                verdict = controller.check_before_turn(ctx.counters, agent_id, active)
                self.audit.emit(ctx, EventType.TERMINATION_CHECK, "system:termination-controller",
                                verdict.as_payload(), status="WARN" if verdict.terminate else "OK")
                if verdict.terminate:
                    return self._terminate(ctx, verdict, t0, seg_start, paced)

                agent = self.agents[agent_id]
                ctx.counters.total_steps += 1
                ctx.counters.turns_per_agent[agent_id] = ctx.counters.turns_per_agent.get(agent_id, 0) + 1
                self.audit.emit(ctx, EventType.AGENT_TURN_STARTED, agent_id, {
                    "step": ctx.counters.total_steps, "agent_turn": ctx.counters.turns_per_agent[agent_id], "role": agent.role,
                })
                decision = agent.act(ctx.state, ctx)
                ctx.counters.estimated_tokens += decision.est_tokens
                sig = decision.signature(agent_id)
                ctx.counters.signature_counts[sig] = ctx.counters.signature_counts.get(sig, 0) + 1
                self.audit.emit(ctx, EventType.AGENT_DECISION, agent_id, {
                    "kind": decision.kind, "summary": decision.summary, "tool_name": decision.tool_name,
                    "tool_args": decision.tool_args, "handoff_to": decision.handoff_to,
                    "signature": sig, "signature_count": ctx.counters.signature_counts[sig],
                    "estimated_tokens": decision.est_tokens, "provider": self.provider.name,
                })
                verdict = controller.check_action(ctx.counters, sig)
                if verdict.terminate:
                    return self._terminate(ctx, verdict, t0, seg_start, paced)

                if decision.kind == "TOOL_CALL":
                    verdict = controller.check_before_tool_call(ctx.counters)
                    if verdict.terminate:
                        return self._terminate(ctx, verdict, t0, seg_start, paced)
                    ctx.counters.tool_calls += 1
                    result = self.gateway.request(ctx, agent_id, decision.tool_name, decision.tool_args or {})
                    if result.counts_as_error:
                        ctx.counters.consecutive_errors += 1
                    elif result.outcome == "EXECUTED":
                        ctx.counters.consecutive_errors = 0
                    if result.outcome == "PENDING_APPROVAL":
                        ctx.state.awaiting_approval_id = result.approval_id
                        ctx.state.scratch["pending_decision"] = decision.model_dump()
                        return self._pause(ctx, result, t0, seg_start, paced)
                    was_degraded = ctx.state.degraded
                    agent.observe(ctx.state, ctx, decision, result)
                    if ctx.state.degraded and not was_degraded:
                        self.audit.emit(ctx, EventType.DEGRADED_MODE_ENTERED, agent_id,
                                        {"reason": ctx.state.degraded_reason}, status="WARN")
                elif decision.kind == "HANDOFF":
                    target = decision.handoff_to
                    if target not in self.agents:
                        raise ValueError(f"agent '{agent_id}' attempted handoff to unknown agent '{target}'")
                    agent.observe(ctx.state, ctx, decision, None)
                    if "plan" in decision.payload and ctx.state.plan is not None:
                        self.audit.emit(ctx, EventType.PLAN_CREATED, agent_id, ctx.state.plan.model_dump())
                    self.audit.emit(ctx, EventType.HANDOFF, agent_id,
                                    {"from": agent_id, "to": target, "summary": decision.summary})
                    ctx.state.next_agent = target
                else:
                    ctx.state.final_output = decision.final_output
                    return self._complete(ctx, t0, seg_start, paced)
                self._save(ctx)
        except Exception as exc:  # noqa: BLE001
            self._fail(ctx, exc, t0, seg_start, paced)

    # ================================================================== transitions
    def _close_segment(self, ctx: RunContext, t0: float, seg_start: float, paced: float) -> float:
        ctx.counters.active_seconds += max(0.0, self.clock.monotonic() - seg_start - paced)
        row = self.db.query_one("SELECT compute_ms FROM runs WHERE run_id=?", (ctx.run_id,))
        return (row["compute_ms"] if row else 0.0) + (time.perf_counter() - t0) * 1000 - paced * 1000

    def _pause(self, ctx: RunContext, result: GatewayResult, t0: float, seg_start: float, paced: float) -> None:
        compute_ms = self._close_segment(ctx, t0, seg_start, paced)
        self.audit.emit(ctx, EventType.RUN_PAUSED, None, {
            "approval_id": result.approval_id, "tool_name": result.tool_name, "risk": result.risk,
            "reason": "consequential action awaiting human approval; nothing executes until a decision is recorded",
        }, status="PENDING")
        self._save(ctx, status="AWAITING_APPROVAL", compute_ms=round(compute_ms, 3))

    def _partial_result(self, ctx: RunContext, note: str) -> dict[str, Any]:
        s = ctx.state
        return {
            "partial": True,
            "title": "Partial result (run did not complete)",
            "note": note,
            "plan": s.plan.model_dump() if s.plan else None,
            "key_findings": [f"{p['title']}: {p['point']}" for p in s.key_points][:6],
            "sources": [{"doc_id": h["doc_id"], "title": h["title"], "score": h["score"]} for h in s.hits][:6],
            "draft_id": s.draft_id,
            "actions": s.action_results,
            "provider": f"{self.provider.name} (rule-based simulation, not an LLM)",
        }

    def _finish_audit(self, ctx: RunContext) -> dict[str, Any]:
        verification = self.verifier.verify(ctx.run_id)
        self.audit.emit(ctx, EventType.AUDIT_VERIFIED, "system:audit-verifier", {
            "complete": verification["complete"], "passed_checks": verification["passed_checks"],
            "total_checks": verification["total_checks"],
            "failed": [c for c in verification["checks"] if not c["passed"]],
        }, status="OK" if verification["complete"] else "ERROR")
        return verification

    def _record_recovery(self, ctx: RunContext, failure_type: str, observed: str, evidence: dict[str, Any]) -> None:
        run = self.db.query_one("SELECT * FROM runs WHERE run_id=?", (ctx.run_id,))
        rec = self.recovery.record(run=run, failure_type=failure_type, observed=observed, evidence=evidence,
                                   config_version=loads(run["config_snapshot"], {}).get("config_version", APP_VERSION),
                                   residual=RECOVERY_RESIDUAL.get(failure_type, ""))
        self.audit.emit(ctx, EventType.RECOVERY_RECORDED, "system:recovery", {
            "recovery_id": rec["recovery_id"], "failure_type": failure_type, "observed": observed,
            "recovery_options": ["POST /api/runs/{run_id}/retry (strategy=recovery)"],
        })

    def _terminate(self, ctx: RunContext, verdict: TerminationDecision, t0: float, seg_start: float, paced: float) -> None:
        ctx.state.terminated = True
        compute_ms = self._close_segment(ctx, t0, seg_start, paced)
        termination = {
            **verdict.as_payload(),
            "status": "TERMINATED_LIMIT_REACHED",
            "at_step": ctx.counters.total_steps,
            "next_agent": ctx.state.next_agent,
            "triggering_event_id": ctx.last_event_id,
        }
        self.audit.emit(ctx, EventType.TERMINATION_TRIGGERED, "system:termination-controller", termination, status="WARN")
        self.audit.emit(ctx, EventType.OPERATOR_NOTIFIED, "system:notifier", {
            "channel": "dashboard", "message": f"Run terminated: {verdict.reason.value} - {verdict.detail}",
        }, status="WARN")
        self._record_recovery(ctx, "TERMINATED_LIMIT_REACHED", verdict.detail,
                              {"termination": termination, "counters": ctx.counters.model_dump()})
        flags = sorted(set(self._flags(ctx.run_id) + ["TERMINATED"]))
        verification = self._finish_audit(ctx)
        if not verification["complete"]:
            flags.append("AUDIT_INCOMPLETE")
        result = self._partial_result(ctx, f"Stopped by the termination controller: {verdict.detail}")
        self.audit.emit(ctx, EventType.RUN_TERMINATED, None, {
            "status": "TERMINATED_LIMIT_REACHED", "reason": verdict.reason.value, "detail": verdict.detail,
            "partial_result_preserved": True,
        }, status="WARN")
        self._save(ctx, status="TERMINATED_LIMIT_REACHED", termination=dumps(termination), result=dumps(result),
                   review_flags=dumps(flags), acceptance="REQUIRES_REVIEW", audit=dumps(verification),
                   ended_at=self.clock.iso_now(), compute_ms=round(compute_ms, 3))

    def _complete(self, ctx: RunContext, t0: float, seg_start: float, paced: float) -> None:
        compute_ms = self._close_segment(ctx, t0, seg_start, paced)
        s = ctx.state
        blocked = [a for a in s.action_results if a["outcome"] == "BLOCKED"]
        failed = [a for a in s.action_results if a["outcome"] == "FAILED"]
        status = "BLOCKED" if blocked else "FAILED" if failed else "COMPLETED_DEGRADED" if s.degraded else "COMPLETED"
        flags = list(self._flags(ctx.run_id))
        monitor = DriftMonitor(ctx.settings.drift_threshold, ctx.settings.retrieval_confidence_floor)
        retrieval = monitor.assess_retrieval(s.max_retrieval_score, s.research_attempted)
        run_row = self.db.query_one("SELECT drift FROM runs WHERE run_id=?", (ctx.run_id,))
        drift = loads(run_row["drift"], {}) or {}
        drift["retrieval"] = retrieval
        if retrieval["low_confidence"]:
            flags.append("LOW_RETRIEVAL_CONFIDENCE")
            self.audit.emit(ctx, EventType.DRIFT_CHECK, "system:drift-monitor", {"stage": "retrieval", **retrieval}, status="WARN")
        if s.degraded:
            flags.append("DEGRADED")
            self._record_recovery(ctx, "COMPLETED_DEGRADED", s.degraded_reason or "degraded", {"counters": ctx.counters.model_dump()})
        if blocked:
            flags.append("ACTIONS_BLOCKED")
        if failed:
            flags.append("ACTION_FAILED")
        verification = self._finish_audit(ctx)
        if not verification["complete"]:
            flags.append("AUDIT_INCOMPLETE")
        flags = sorted(set(flags))
        acceptance = "ACCEPTED" if status == "COMPLETED" and not flags else "REQUIRES_REVIEW"
        self.audit.emit(ctx, EventType.RUN_FAILED if status == "FAILED" else EventType.RUN_COMPLETED, None, {
            "status": status, "acceptance": acceptance, "review_flags": flags,
            "actions": [{k: a.get(k) for k in ("action_id", "tool_name", "outcome", "block_reason")} for a in s.action_results],
            "error": failed[0]["error"] if failed else None,
        }, status="OK" if status == "COMPLETED" else "WARN")
        self._save(ctx, status=status, result=dumps(s.final_output), review_flags=dumps(flags), acceptance=acceptance,
                   drift=dumps(drift), audit=dumps(verification), ended_at=self.clock.iso_now(),
                   compute_ms=round(compute_ms, 3))
        parent = ctx.extras["run"].get("parent_run_id")
        if parent and status == "COMPLETED":
            self.recovery.mark_recovered(parent, ctx.run_id, "Retried as a new run with the fault removed; completed normally")

    def _fail(self, ctx: RunContext, exc: Exception, t0: float, seg_start: float, paced: float) -> None:
        error = f"{type(exc).__name__}: {exc}"
        ctx.state.terminated = True
        try:
            compute_ms = self._close_segment(ctx, t0, seg_start, paced)
            self._record_recovery(ctx, "FAILED", error, {"counters": ctx.counters.model_dump()})
            self.audit.emit(ctx, EventType.RUN_FAILED, None, {"status": "FAILED", "error": error}, status="ERROR")
        except Exception:  # noqa: BLE001 - never lose the failure status itself
            compute_ms = 0.0
        self._save(ctx, status="FAILED", error=error, acceptance="REQUIRES_REVIEW",
                   result=dumps(self._partial_result(ctx, f"Run failed: {error}")),
                   review_flags=dumps(sorted(set(self._flags(ctx.run_id) + ["FAILED"]))),
                   ended_at=self.clock.iso_now(), compute_ms=round(compute_ms, 3))
