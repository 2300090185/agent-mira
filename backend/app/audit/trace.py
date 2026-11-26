"""TraceService: joins task, run, events, agents, tools and approvals for a reviewer."""
from __future__ import annotations

from typing import Any

from app.audit.verifier import AuditVerifier
from app.core.util import loads
from app.events.store import EventStore
from app.persistence.db import Database


def decode_run(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if row is None:
        return None
    out = dict(row)
    for key, default in (("config_snapshot", {}), ("state", {}), ("counters", {}), ("termination", None),
                         ("result", None), ("review_flags", []), ("drift", None), ("audit", None)):
        out[key] = loads(row.get(key), default)
    out["is_demo"] = bool(row.get("is_demo"))
    return out


class TraceService:
    def __init__(self, db: Database, store: EventStore, verifier: AuditVerifier) -> None:
        self.db = db
        self.store = store
        self.verifier = verifier

    def events(self, run_id: str, event_type: str | None = None, agent_id: str | None = None,
               status: str | None = None, q: str | None = None) -> list[dict[str, Any]]:
        out = []
        for e in self.store.list_for_run(run_id):
            d = e.model_dump(mode="json")
            if event_type and d["event_type"] != event_type:
                continue
            if agent_id and d["agent_id"] != agent_id:
                continue
            if status and d["status"] != status:
                continue
            if q and q.lower() not in str(d).lower():
                continue
            out.append(d)
        return out

    def trace(self, run_id: str) -> dict[str, Any] | None:
        run = decode_run(self.db.query_one("SELECT * FROM runs WHERE run_id=?", (run_id,)))
        if run is None:
            return None
        task = self.db.query_one("SELECT * FROM tasks WHERE task_id=?", (run["task_id"],))
        if task:
            task = {**task, "validation": loads(task.get("validation"), None), "is_demo": bool(task["is_demo"])}
        executions = []
        for x in self.db.query("SELECT * FROM tool_executions WHERE run_id=? ORDER BY started_at", (run_id,)):
            executions.append({**x, "args": loads(x["args"], {}), "result": loads(x["result"], None),
                               "sanctioned": None if x["sanctioned"] is None else bool(x["sanctioned"])})
        approvals = []
        for a in self.db.query("SELECT * FROM approvals WHERE run_id=? ORDER BY created_at", (run_id,)):
            approvals.append({**a, "original_args": loads(a["original_args"], {}), "final_args": loads(a["final_args"], None),
                              "execution_result": loads(a["execution_result"], None)})
        recovery = [{**r, "evidence": loads(r["evidence"], {})}
                    for r in self.db.query("SELECT * FROM recovery_records WHERE run_id=? OR recovery_run_id=?", (run_id, run_id))]
        events = self.events(run_id)
        agents: dict[str, dict[str, Any]] = {}
        for e in events:
            if e["event_type"] == "AGENT_TURN_STARTED":
                a = agents.setdefault(e["agent_id"], {"agent_id": e["agent_id"], "turns": 0, "tool_calls": 0})
                a["turns"] += 1
            if e["event_type"] == "TOOL_CALL_REQUESTED" and e["agent_id"]:
                agents.setdefault(e["agent_id"], {"agent_id": e["agent_id"], "turns": 0, "tool_calls": 0})["tool_calls"] += 1
        children = [r["run_id"] for r in self.db.query("SELECT run_id FROM runs WHERE parent_run_id=?", (run_id,))]
        return {
            "run": run,
            "task": task,
            "events": events,
            "tool_executions": executions,
            "approvals": approvals,
            "recovery_records": recovery,
            "agents": list(agents.values()),
            "audit_verification": self.verifier.verify(run_id),
            "child_runs": children,
        }
