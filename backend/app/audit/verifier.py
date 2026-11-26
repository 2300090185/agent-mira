"""Audit completeness verifier (O4 / NT-3).

Recomputes the hash chain and checks that the execution chain is complete and
correlated. A run that fails any check is flagged AUDIT_INCOMPLETE.
"""
from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from app.core.util import loads
from app.events.models import TERMINAL_EVENT_TYPES, EventType
from app.events.store import GENESIS_HASH, compute_event_hash, row_to_event
from app.persistence.db import Database

RESOLVING_TYPES = {"TOOL_CALL_COMPLETED", "TOOL_CALL_FAILED", "TOOL_CALL_BLOCKED", "APPROVAL_REQUESTED"}
ACTIVE_STATUSES = {"CREATED", "RUNNING", "AWAITING_APPROVAL"}


class AuditVerifier:
    def __init__(self, db: Database) -> None:
        self.db = db

    def verify(self, run_id: str) -> dict[str, Any]:
        run = self.db.query_one("SELECT run_id, task_id, status FROM runs WHERE run_id=?", (run_id,))
        rows = self.db.query("SELECT * FROM events WHERE run_id=? ORDER BY sequence", (run_id,))
        checks: list[dict[str, Any]] = []

        def check(name: str, passed: bool, detail: str = "") -> None:
            checks.append({"check": name, "passed": bool(passed), "detail": detail})

        check("run_exists", run is not None, "" if run else "run record missing")
        check("has_events", bool(rows), f"{len(rows)} events")

        # schema validity
        events, schema_errors = [], []
        for row in rows:
            try:
                events.append(row_to_event(row))
            except (ValidationError, ValueError) as exc:
                schema_errors.append(f"seq {row.get('sequence')}: {exc.__class__.__name__}")
        check("schema_valid", not schema_errors, "; ".join(schema_errors[:3]))

        # contiguous sequence
        seqs = [r["sequence"] for r in rows]
        check("sequence_contiguous", seqs == list(range(1, len(seqs) + 1)),
              "" if seqs == list(range(1, len(seqs) + 1)) else f"gap or reorder in sequence {seqs[:10]}...")

        # hash chain
        chain_errors = []
        prev = GENESIS_HASH
        for row in rows:
            body = {k: row[k] for k in ("event_id", "event_type", "schema_version", "task_id", "run_id", "agent_id",
                                        "timestamp", "sequence", "correlation_id", "causation_id", "status", "prev_hash")}
            body["payload"] = loads(row["payload"], {})
            if row["prev_hash"] != prev:
                chain_errors.append(f"seq {row['sequence']}: prev_hash mismatch")
            if compute_event_hash(body) != row["hash"]:
                chain_errors.append(f"seq {row['sequence']}: content hash mismatch (modified)")
            prev = row["hash"]
        check("hash_chain_intact", not chain_errors, "; ".join(chain_errors[:3]))

        # correlation
        bad_corr = [r["sequence"] for r in rows if r["correlation_id"] != run_id
                    or (run and r["task_id"] != run["task_id"])]
        check("correlation_consistent", not bad_corr, f"bad correlation at {bad_corr[:5]}" if bad_corr else "")

        # causation references
        seen: set[str] = set()
        bad_cause = []
        for i, r in enumerate(rows):
            if i == 0:
                if r["causation_id"] is not None:
                    bad_cause.append(r["sequence"])
            elif r["causation_id"] is None or r["causation_id"] not in seen:
                bad_cause.append(r["sequence"])
            seen.add(r["event_id"])
        check("causation_chain_valid", not bad_cause, f"missing/unknown causation at {bad_cause[:5]}" if bad_cause else "")

        # every tool call request is resolved
        requested, resolved = {}, set()
        for e in events:
            call_id = e.payload.get("call_id")
            if e.event_type is EventType.TOOL_CALL_REQUESTED:
                requested[call_id] = e.sequence
            elif e.event_type.value in RESOLVING_TYPES and call_id:
                resolved.add(call_id)
        unresolved = [cid for cid in requested if cid not in resolved]
        check("tool_calls_resolved", not unresolved, f"unresolved calls: {unresolved[:3]}" if unresolved else "")

        # approvals audited
        approvals = self.db.query("SELECT approval_id, status FROM approvals WHERE run_id=?", (run_id,))
        req_ids = {e.payload.get("approval_id") for e in events if e.event_type is EventType.APPROVAL_REQUESTED}
        dec_ids = {e.payload.get("approval_id") for e in events
                   if e.event_type in (EventType.APPROVAL_DECIDED, EventType.APPROVAL_EXPIRED)}
        missing = [a["approval_id"] for a in approvals
                   if a["approval_id"] not in req_ids or (a["status"] != "PENDING" and a["approval_id"] not in dec_ids)]
        check("approvals_audited", not missing, f"approvals without audit events: {missing[:3]}" if missing else "")

        # every executed consequential action is linked to an approval or flagged ablation
        execs = self.db.query("SELECT execution_id, risk, approval_id, sanctioned FROM tool_executions WHERE run_id=?", (run_id,))
        unlinked = [x["execution_id"] for x in execs if x["risk"] == "CONSEQUENTIAL" and x["approval_id"] is None
                    and x["sanctioned"] != 0]
        check("consequential_actions_linked", not unlinked, f"unlinked executions: {unlinked[:3]}" if unlinked else "")

        # lifecycle
        starts_ok = bool(events) and events[0].event_type is EventType.RUN_CREATED
        is_active = run is not None and run["status"] in ACTIVE_STATUSES
        ends_ok = is_active or (bool(events) and events[-1].event_type in TERMINAL_EVENT_TYPES)
        check("lifecycle_complete", starts_ok and ends_ok,
              "" if starts_ok and ends_ok else "missing RUN_CREATED or terminal event")

        passed = sum(1 for c in checks if c["passed"])
        return {
            "run_id": run_id,
            "complete": passed == len(checks),
            "passed_checks": passed,
            "total_checks": len(checks),
            "checks": checks,
            "event_count": len(rows),
        }
