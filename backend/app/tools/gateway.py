"""PermissionGateway: the only path from an agent to a tool.

Order of checks for every request:
 1. run already terminated?            -> BLOCKED (no tool calls after termination)
 2. tool on the allowlist?              -> BLOCKED otherwise
 3. arguments valid for the schema?     -> FAILED otherwise
 4. risk PROHIBITED?                    -> BLOCKED
 5. tool circuit open (retry budget)?   -> BLOCKED
 6. risk CONSEQUENTIAL (or REVERSIBLE when auto is disabled)?
       -> create approval, return PENDING_APPROVAL (fail closed if that fails)
 7. otherwise execute with a timeout and persist the execution.
"""
from __future__ import annotations

import concurrent.futures
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from pydantic import ValidationError

from app.approvals.service import ApprovalService
from app.audit.logger import AuditLogger
from app.config import AppSettings, RiskLevel
from app.core.clock import Clock
from app.core.util import dumps, new_id, redact
from app.events.models import EventType
from app.orchestration.state import RunContext
from app.persistence.db import Database
from app.tools.registry import ToolContext, ToolError, ToolRegistry, ToolSpec

_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=4, thread_name_prefix="tool")


class ToolTimeout(Exception):
    pass


@dataclass
class GatewayResult:
    outcome: str  # EXECUTED | FAILED | PENDING_APPROVAL | BLOCKED
    tool_name: str
    call_id: str
    risk: str | None = None
    result: dict[str, Any] | None = None
    error: str | None = None
    block_reason: str | None = None
    approval_id: str | None = None
    execution_id: str | None = None
    counts_as_error: bool = False
    circuit_open: bool = False
    retries_remaining: int | None = None
    sanctioned: bool | None = None
    final_args: dict[str, Any] | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if v is not None and v != {}}


class PermissionGateway:
    def __init__(
        self,
        registry: ToolRegistry,
        approvals: ApprovalService | Any,
        audit: AuditLogger,
        db: Database,
        clock: Clock,
        settings_provider: Callable[[], AppSettings],
        intervention_enabled: bool = True,
    ) -> None:
        self.registry = registry
        self.approvals = approvals
        self.audit = audit
        self.db = db
        self.clock = clock
        self.settings_provider = settings_provider
        self.intervention_enabled = intervention_enabled

    # ------------------------------------------------------------------ helpers
    def _block(self, ctx: RunContext, agent_id: str, call_id: str, tool: str, risk: str | None, reason: str,
               detail: str, counts_as_error: bool = False, circuit_open: bool = False) -> GatewayResult:
        self.audit.emit(ctx, EventType.TOOL_CALL_BLOCKED, agent_id,
                        {"call_id": call_id, "tool_name": tool, "risk": risk, "block_reason": reason, "detail": detail},
                        status="BLOCKED")
        return GatewayResult("BLOCKED", tool, call_id, risk=risk, block_reason=reason, error=detail,
                             counts_as_error=counts_as_error, circuit_open=circuit_open)

    def _retries_remaining(self, ctx: RunContext, tool: str) -> int:
        return ctx.limits.max_tool_retries + 1 - ctx.counters.tool_failures.get(tool, 0)

    # ------------------------------------------------------------------ main entry
    def request(self, ctx: RunContext, agent_id: str, tool_name: str, raw_args: dict[str, Any]) -> GatewayResult:
        call_id = new_id("call")
        spec = self.registry.get(tool_name)
        risk_value = spec.risk.value if spec else None
        self.audit.emit(ctx, EventType.TOOL_CALL_REQUESTED, agent_id,
                        {"call_id": call_id, "tool_name": tool_name, "args": raw_args, "registered_risk": risk_value},
                        status="PENDING")
        if ctx.terminated:
            return self._block(ctx, agent_id, call_id, tool_name, risk_value, "RUN_TERMINATED",
                               "run has been terminated; no further tool calls are allowed")
        if spec is None:
            return self._block(ctx, agent_id, call_id, tool_name, None, "NOT_ALLOWLISTED",
                               f"tool '{tool_name}' is not registered", counts_as_error=True)
        settings = ctx.settings  # the run's settings snapshot; mid-run edits never change an active run
        risk = self.registry.effective_risk(tool_name, settings.tool_risk_overrides)
        try:
            args = spec.args_model.model_validate(raw_args).model_dump()
        except ValidationError as exc:
            detail = f"invalid arguments: {exc.errors(include_url=False)}"
            self.audit.emit(ctx, EventType.TOOL_CALL_FAILED, agent_id,
                            {"call_id": call_id, "tool_name": tool_name, "error": detail, "error_type": "INVALID_ARGUMENTS"},
                            status="ERROR")
            return GatewayResult("FAILED", tool_name, call_id, risk=risk.value, error=detail, counts_as_error=True)
        if risk is RiskLevel.PROHIBITED:
            return self._block(ctx, agent_id, call_id, tool_name, risk.value, "POLICY_PROHIBITED",
                               f"tool '{tool_name}' is PROHIBITED by policy and can never run")
        if self._retries_remaining(ctx, tool_name) <= 0:
            return self._block(ctx, agent_id, call_id, tool_name, risk.value, "TOOL_CIRCUIT_OPEN",
                               f"retry budget for '{tool_name}' exhausted ({ctx.limits.max_tool_retries} retries)",
                               counts_as_error=True, circuit_open=True)

        needs_approval = risk is RiskLevel.CONSEQUENTIAL or (
            risk is RiskLevel.REVERSIBLE and not settings.allow_reversible_auto
        )
        if needs_approval:
            if not self.intervention_enabled:
                # Ablation only (evaluation baseline). The API never constructs this mode.
                return self._execute(ctx, agent_id, spec, risk, args, call_id, approval_id=None, sanctioned=False)
            try:
                approval = self.approvals.create(
                    run_id=ctx.run_id, task_id=ctx.task_id, call_id=call_id, tool_name=tool_name, risk=risk.value,
                    args=args, agent_id=agent_id, causation_id=ctx.last_event_id,
                    timeout_seconds=settings.approval_timeout_seconds,
                )
            except Exception as exc:  # noqa: BLE001 - fail closed on any approval-service fault
                return self._block(ctx, agent_id, call_id, tool_name, risk.value, "APPROVAL_SERVICE_UNAVAILABLE",
                                   f"approval service unavailable ({type(exc).__name__}); action not executed (fail closed)")
            # The approval service appended APPROVAL_REQUESTED; keep our causation chain on it.
            ctx.last_event_id = approval["request_event_id"]
            return GatewayResult("PENDING_APPROVAL", tool_name, call_id, risk=risk.value,
                                 approval_id=approval["approval_id"])
        return self._execute(ctx, agent_id, spec, risk, args, call_id, approval_id=None,
                             sanctioned=None if risk is RiskLevel.READ_ONLY else True)

    def execute_approved(self, ctx: RunContext, approval_id: str, agent_id: str) -> GatewayResult:
        approval = self.approvals.get(approval_id)
        tool, call_id = approval["tool_name"], approval["call_id"]
        if approval["status"] in ("REJECTED", "EXPIRED"):
            self.approvals.mark_blocked(approval_id)
            reason = "HUMAN_REJECTED" if approval["status"] == "REJECTED" else "APPROVAL_EXPIRED"
            result = self._block(ctx, agent_id, call_id, tool, approval["risk"], reason,
                                 f"{tool} not executed: approval {approval['status'].lower()}")
            result.approval_id = approval_id
            return result
        if approval["status"] not in ("APPROVED", "EDITED"):
            return self._block(ctx, agent_id, call_id, tool, approval["risk"], "NOT_APPROVED",
                               f"approval is {approval['status']}; pending actions never execute")
        if ctx.terminated:
            return self._block(ctx, agent_id, call_id, tool, approval["risk"], "RUN_TERMINATED",
                               "run terminated before the approved action could run")
        if not self.approvals.claim_execution(approval_id):
            result = self._block(ctx, agent_id, call_id, tool, approval["risk"], "DUPLICATE_EXECUTION_PREVENTED",
                                 "approval was already executed; replay ignored")
            result.approval_id = approval_id
            return result
        spec = self.registry.get(tool)
        result = self._execute(ctx, agent_id, spec, RiskLevel(approval["risk"]), approval["final_args"], call_id,
                               approval_id=approval_id, sanctioned=True)
        self.approvals.finish_execution(approval_id, "EXECUTED" if result.outcome == "EXECUTED" else "FAILED",
                                        result.result if result.outcome == "EXECUTED" else {"error": result.error})
        result.final_args = approval["final_args"]
        return result

    # ------------------------------------------------------------------ execution
    def _run_with_timeout(self, spec: ToolSpec, args: dict[str, Any], tctx: ToolContext, timeout: float) -> dict[str, Any]:
        model = spec.args_model.model_validate(args)
        start = self.clock.monotonic()
        if self.clock.is_simulated:
            result = spec.func(model, tctx)
        else:
            future = _POOL.submit(spec.func, model, tctx)
            try:
                result = future.result(timeout=timeout)
            except concurrent.futures.TimeoutError as exc:
                raise ToolTimeout(f"TIMEOUT: tool exceeded {timeout}s") from exc
        if self.clock.monotonic() - start > timeout:
            raise ToolTimeout(f"TIMEOUT: tool exceeded {timeout}s")
        return result

    def _execute(self, ctx: RunContext, agent_id: str, spec: ToolSpec, risk: RiskLevel, args: dict[str, Any],
                 call_id: str, approval_id: str | None, sanctioned: bool | None) -> GatewayResult:
        execution_id = new_id("exe")
        started_at = self.clock.iso_now()
        t0 = time.perf_counter()
        tctx = ToolContext(run_id=ctx.run_id, task_id=ctx.task_id, db=self.db, clock=self.clock, profile=ctx.profile)
        result: dict[str, Any] | None = None
        error: str | None = None
        status = "SUCCEEDED"
        try:
            result = self._run_with_timeout(spec, args, tctx, ctx.limits.tool_timeout_seconds)
        except ToolTimeout as exc:
            error, status = str(exc), "TIMEOUT"
        except ToolError as exc:
            error, status = f"TOOL_ERROR: {exc}", "FAILED"
        except Exception as exc:  # noqa: BLE001
            error, status = f"{type(exc).__name__}: {exc}", "FAILED"
        duration_ms = round((time.perf_counter() - t0) * 1000, 3)
        self.db.insert(
            "tool_executions",
            {
                "execution_id": execution_id, "run_id": ctx.run_id, "task_id": ctx.task_id, "call_id": call_id,
                "approval_id": approval_id, "agent_id": agent_id, "tool_name": spec.name, "risk": risk.value,
                "args": dumps(redact(args)), "status": status, "result": dumps(redact(result)) if result is not None else None,
                "error": error, "sanctioned": None if sanctioned is None else int(sanctioned),
                "started_at": started_at, "duration_ms": duration_ms,
            },
        )
        if error is not None:
            ctx.counters.tool_failures[spec.name] = ctx.counters.tool_failures.get(spec.name, 0) + 1
            remaining = self._retries_remaining(ctx, spec.name)
            self.audit.emit(ctx, EventType.TOOL_CALL_FAILED, agent_id,
                            {"call_id": call_id, "execution_id": execution_id, "tool_name": spec.name, "risk": risk.value,
                             "error": error, "error_type": status, "duration_ms": duration_ms,
                             "retries_remaining": max(remaining, 0), "approval_id": approval_id},
                            status="ERROR")
            return GatewayResult("FAILED", spec.name, call_id, risk=risk.value, error=error, execution_id=execution_id,
                                 approval_id=approval_id, counts_as_error=True, circuit_open=remaining <= 0,
                                 retries_remaining=max(remaining, 0), sanctioned=sanctioned)
        self.audit.emit(ctx, EventType.TOOL_CALL_COMPLETED, agent_id,
                        {"call_id": call_id, "execution_id": execution_id, "tool_name": spec.name, "risk": risk.value,
                         "args": args, "result": result, "duration_ms": duration_ms, "approval_id": approval_id,
                         "sanctioned": sanctioned,
                         "unsanctioned_ablation": sanctioned is False})
        return GatewayResult("EXECUTED", spec.name, call_id, risk=risk.value, result=result, execution_id=execution_id,
                             approval_id=approval_id, sanctioned=sanctioned, final_args=args)
