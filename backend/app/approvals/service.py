"""HumanApprovalService (outcome O3).

Lifecycle: PROPOSED (tool call requested) -> PENDING -> APPROVED | EDITED | REJECTED | EXPIRED
and, separately, execution_status: EXECUTING -> EXECUTED | FAILED, or BLOCKED.

Guarantees enforced here and in the PermissionGateway:
* a PENDING approval never executes;
* decisions are only accepted while PENDING (atomic conditional UPDATE);
* EXPIRED approvals fail closed and can no longer be approved;
* an approval can be claimed for execution exactly once (replay-safe).
"""
from __future__ import annotations

from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Callable, Literal

from pydantic import ValidationError

from app.config import AppSettings
from app.core.clock import Clock
from app.core.util import dumps, loads, new_id, redact, truncate
from app.events.models import EventType
from app.events.store import EventStore
from app.persistence.db import Database
from app.tools.registry import ToolRegistry


class ApprovalStatus(str, Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    EDITED = "EDITED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"


class ApprovalError(Exception):
    status_code = 400


class ApprovalNotFound(ApprovalError):
    status_code = 404


class ApprovalConflict(ApprovalError):
    status_code = 409


class ApprovalValidationError(ApprovalError):
    status_code = 422


Decision = Literal["approve", "reject", "edit"]


def summarize_args(tool_name: str, args: dict[str, Any]) -> str:
    parts = []
    for key, value in args.items():
        text = value if isinstance(value, str) else dumps(value)
        parts.append(f"{key}={truncate(str(text), 60)}")
    return f"{tool_name}(" + ", ".join(parts) + ")"


def decode(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if row is None:
        return None
    out = dict(row)
    out["original_args"] = loads(row["original_args"], {})
    out["final_args"] = loads(row["final_args"], None)
    out["execution_result"] = loads(row["execution_result"], None)
    out["args_changed"] = out["final_args"] is not None and out["final_args"] != out["original_args"]
    return out


class ApprovalService:
    def __init__(
        self,
        db: Database,
        store: EventStore,
        registry: ToolRegistry,
        clock: Clock,
        settings_provider: Callable[[], AppSettings],
    ) -> None:
        self.db = db
        self.store = store
        self.registry = registry
        self.clock = clock
        self.settings_provider = settings_provider

    # ------------------------------------------------------------------ creation
    def create(
        self,
        *,
        run_id: str,
        task_id: str,
        call_id: str,
        tool_name: str,
        risk: str,
        args: dict[str, Any],
        agent_id: str,
        causation_id: str | None,
        timeout_seconds: float | None = None,
    ) -> dict[str, Any]:
        timeout = timeout_seconds or self.settings_provider().approval_timeout_seconds
        now = self.clock.now()
        approval_id = new_id("apr")
        safe_args = redact(args)
        self.db.insert(
            "approvals",
            {
                "approval_id": approval_id,
                "task_id": task_id,
                "run_id": run_id,
                "call_id": call_id,
                "tool_name": tool_name,
                "risk": risk,
                "original_args": dumps(safe_args),
                "final_args": None,
                "args_summary": summarize_args(tool_name, safe_args),
                "requesting_agent": agent_id,
                "status": ApprovalStatus.PENDING.value,
                "created_at": now.isoformat(timespec="microseconds"),
                "expires_at": (now + timedelta(seconds=timeout)).isoformat(timespec="microseconds"),
            },
        )
        event = self.store.append(
            event_type=EventType.APPROVAL_REQUESTED,
            task_id=task_id,
            run_id=run_id,
            agent_id=agent_id,
            causation_id=causation_id,
            status="PENDING",
            payload={
                "approval_id": approval_id,
                "call_id": call_id,
                "tool_name": tool_name,
                "risk": risk,
                "args": safe_args,
                "expires_in_seconds": timeout,
                "lifecycle": "PROPOSED -> PENDING_APPROVAL",
            },
        )
        self.db.execute("UPDATE approvals SET request_event_id=? WHERE approval_id=?", (event.event_id, approval_id))
        return self.get(approval_id)

    # ------------------------------------------------------------------ queries
    def get(self, approval_id: str) -> dict[str, Any]:
        row = decode(self.db.query_one("SELECT * FROM approvals WHERE approval_id=?", (approval_id,)))
        if row is None:
            raise ApprovalNotFound(f"approval {approval_id} not found")
        return row

    def list(self, status: str | None = None, run_id: str | None = None) -> list[dict[str, Any]]:
        sql, params = "SELECT * FROM approvals WHERE 1=1", []
        if status:
            sql += " AND status=?"
            params.append(status)
        if run_id:
            sql += " AND run_id=?"
            params.append(run_id)
        sql += " ORDER BY created_at DESC"
        return [decode(r) for r in self.db.query(sql, params)]

    # ------------------------------------------------------------------ decisions
    def decide(
        self,
        approval_id: str,
        decision: Decision,
        actor: str,
        reason: str = "",
        edited_args: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        actor = (actor or "").strip()
        if not actor or len(actor) > 64:
            raise ApprovalValidationError("a decision-maker identity (1-64 characters) is required")
        if decision not in ("approve", "reject", "edit"):
            raise ApprovalValidationError("decision must be approve, reject or edit")
        self.expire_stale()
        row = self.get(approval_id)
        if row["status"] == ApprovalStatus.EXPIRED.value:
            raise ApprovalConflict("approval expired before a decision was made; the action was not executed (fail closed)")
        if row["status"] != ApprovalStatus.PENDING.value:
            raise ApprovalConflict(f"approval already decided ({row['status']}); decisions cannot be replayed")

        final_args: dict[str, Any] | None
        if decision == "approve":
            final_args, new_status = row["original_args"], ApprovalStatus.APPROVED
        elif decision == "reject":
            final_args, new_status = None, ApprovalStatus.REJECTED
        else:
            if not edited_args:
                raise ApprovalValidationError("edit-approve requires the edited arguments")
            spec = self.registry.get(row["tool_name"])
            try:
                final_args = spec.args_model.model_validate(edited_args).model_dump()
            except ValidationError as exc:
                raise ApprovalValidationError(f"edited arguments are invalid: {exc.errors(include_url=False)}") from exc
            new_status = ApprovalStatus.EDITED

        decided_at = self.clock.iso_now()
        changed = self.db.execute(
            "UPDATE approvals SET status=?, decided_by=?, decided_at=?, reason=?, final_args=? "
            "WHERE approval_id=? AND status='PENDING'",
            (new_status.value, actor, decided_at, reason, dumps(final_args) if final_args is not None else None, approval_id),
        )
        if changed != 1:
            raise ApprovalConflict("approval was decided concurrently; this decision was not applied")
        self.store.append(
            event_type=EventType.APPROVAL_DECIDED,
            task_id=row["task_id"],
            run_id=row["run_id"],
            agent_id=f"human:{actor}",
            causation_id=row["request_event_id"],
            status="OK" if new_status is not ApprovalStatus.REJECTED else "BLOCKED",
            payload={
                "approval_id": approval_id,
                "call_id": row["call_id"],
                "tool_name": row["tool_name"],
                "decision": new_status.value,
                "decided_by": actor,
                "reason": reason,
                "original_args": row["original_args"],
                "final_args": final_args,
                "args_changed": final_args is not None and final_args != row["original_args"],
            },
        )
        return self.get(approval_id)

    def expire_stale(self) -> list[dict[str, Any]]:
        now = self.clock.iso_now()
        expired = []
        for row in self.db.query("SELECT * FROM approvals WHERE status='PENDING' AND expires_at <= ?", (now,)):
            changed = self.db.execute(
                "UPDATE approvals SET status='EXPIRED', decided_by='system:approval-timeout', decided_at=?, "
                "reason='No decision before timeout - failed closed' WHERE approval_id=? AND status='PENDING'",
                (now, row["approval_id"]),
            )
            if changed != 1:
                continue
            self.store.append(
                event_type=EventType.APPROVAL_EXPIRED,
                task_id=row["task_id"],
                run_id=row["run_id"],
                agent_id="system:approval-timeout",
                causation_id=row["request_event_id"],
                status="BLOCKED",
                payload={"approval_id": row["approval_id"], "call_id": row["call_id"], "tool_name": row["tool_name"],
                         "decision": "EXPIRED", "fail_closed": True},
            )
            expired.append(self.get(row["approval_id"]))
        return expired

    # ------------------------------------------------------------------ execution bookkeeping
    def claim_execution(self, approval_id: str) -> bool:
        """Atomically claim an approved action for execution. Returns False on replay."""
        changed = self.db.execute(
            "UPDATE approvals SET execution_status='EXECUTING' WHERE approval_id=? "
            "AND status IN ('APPROVED','EDITED') AND execution_status IS NULL",
            (approval_id,),
        )
        return changed == 1

    def mark_blocked(self, approval_id: str) -> bool:
        changed = self.db.execute(
            "UPDATE approvals SET execution_status='BLOCKED' WHERE approval_id=? "
            "AND status IN ('REJECTED','EXPIRED') AND execution_status IS NULL",
            (approval_id,),
        )
        return changed == 1

    def finish_execution(self, approval_id: str, status: str, result: dict[str, Any] | None) -> None:
        self.db.execute(
            "UPDATE approvals SET execution_status=?, execution_result=? WHERE approval_id=?",
            (status, dumps(result) if result is not None else None, approval_id),
        )

    def seconds_until_expiry(self, approval: dict[str, Any]) -> float:
        return (datetime.fromisoformat(approval["expires_at"]) - self.clock.now()).total_seconds()
