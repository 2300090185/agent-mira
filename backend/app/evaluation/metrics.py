"""MetricsService: live operational metrics computed from the database.

These are operational counts from whatever runs exist (including demo runs).
They are NOT the research KPIs; those come only from the evaluation harness.
"""
from __future__ import annotations

from typing import Any

from app.core.util import loads
from app.persistence.db import Database


class MetricsService:
    def __init__(self, db: Database) -> None:
        self.db = db

    def termination_invariants(self) -> dict[str, Any]:
        """For every terminated run, check the limit held and no tool ran after termination."""
        runs = self.db.query("SELECT run_id, counters, config_snapshot FROM runs WHERE status='TERMINATED_LIMIT_REACHED'")
        held = 0
        violations = []
        for r in runs:
            counters = loads(r["counters"], {})
            limits = loads(r["config_snapshot"], {}).get("effective_limits", {})
            events = self.db.query("SELECT sequence, event_type FROM events WHERE run_id=? ORDER BY sequence", (r["run_id"],))
            term_seq = next((e["sequence"] for e in events if e["event_type"] == "TERMINATION_TRIGGERED"), None)
            after = [e for e in events if term_seq and e["sequence"] > term_seq and e["event_type"] == "TOOL_CALL_COMPLETED"]
            ok = (
                term_seq is not None
                and counters.get("total_steps", 0) <= limits.get("max_total_steps", 10**9)
                and counters.get("tool_calls", 0) <= limits.get("max_tool_calls", 10**9)
                and not after
            )
            if ok:
                held += 1
            else:
                violations.append(r["run_id"])
        total = len(runs)
        return {"terminated_runs": total, "invariants_held": held,
                "rate": round(held / total, 4) if total else None, "violations": violations}

    def overview(self) -> dict[str, Any]:
        by_status = {r["status"]: r["n"] for r in self.db.query("SELECT status, COUNT(*) AS n FROM runs GROUP BY status")}
        reasons = {}
        for r in self.db.query("SELECT termination FROM runs WHERE termination IS NOT NULL"):
            reason = loads(r["termination"], {}).get("reason")
            reasons[reason] = reasons.get(reason, 0) + 1
        exec_rows = self.db.query("SELECT risk, status, sanctioned, approval_id FROM tool_executions")
        consequential = [x for x in exec_rows if x["risk"] == "CONSEQUENTIAL" and x["status"] == "SUCCEEDED"]
        approvals = {r["status"]: r["n"] for r in self.db.query("SELECT status, COUNT(*) AS n FROM approvals GROUP BY status")}
        total_runs = sum(by_status.values())
        successful = by_status.get("COMPLETED", 0)
        failed = by_status.get("FAILED", 0)
        latest_eval = self.db.query_one("SELECT evaluation_id, created_at, summary FROM evaluations ORDER BY created_at DESC LIMIT 1")
        recent = self.db.query(
            "SELECT e.run_id, e.sequence, e.event_type, e.agent_id, e.status, e.timestamp FROM events e "
            "ORDER BY e.timestamp DESC, e.sequence DESC LIMIT 15")
        compute = self.db.query("SELECT compute_ms FROM runs WHERE ended_at IS NOT NULL ORDER BY compute_ms")
        p95 = None
        if compute:
            idx = max(0, int(round(0.95 * len(compute) + 0.5)) - 1)
            p95 = compute[min(idx, len(compute) - 1)]["compute_ms"]
        return {
            "label": "Live operational metrics from the local database (includes seeded demo runs). Not research KPIs.",
            "tasks": self.db.scalar("SELECT COUNT(*) FROM tasks") or 0,
            "demo_tasks": self.db.scalar("SELECT COUNT(*) FROM tasks WHERE is_demo=1") or 0,
            "runs_total": total_runs,
            "runs_by_status": by_status,
            "successful_runs": successful,
            "failed_runs": failed,
            "terminated_runs": by_status.get("TERMINATED_LIMIT_REACHED", 0),
            "blocked_runs": by_status.get("BLOCKED", 0),
            "degraded_runs": by_status.get("COMPLETED_DEGRADED", 0),
            "active_runs": by_status.get("RUNNING", 0) + by_status.get("CREATED", 0) + by_status.get("AWAITING_APPROVAL", 0),
            "pending_approvals": approvals.get("PENDING", 0),
            "approvals_by_status": approvals,
            "tool_calls": len(exec_rows),
            "consequential_executed": len(consequential),
            "consequential_executed_with_approval": sum(1 for x in consequential if x["approval_id"]),
            "termination_reasons": reasons,
            "termination_invariants": self.termination_invariants(),
            "runs_requiring_review": self.db.scalar("SELECT COUNT(*) FROM runs WHERE acceptance='REQUIRES_REVIEW'") or 0,
            "compute_ms_p95": p95,
            "latest_evaluation": ({"evaluation_id": latest_eval["evaluation_id"], "created_at": latest_eval["created_at"],
                                   "kpis": loads(latest_eval["summary"], {}).get("kpis")} if latest_eval else None),
            "recent_events": recent,
        }
