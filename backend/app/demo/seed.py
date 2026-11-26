"""Seed clearly labelled demo records (is_demo = 1, titles prefixed "[DEMO]").

Seeded runs are real executions of the system on demo scenarios, but they are
demonstration data, not experimental measurements. Research KPIs come only
from the evaluation harness (evaluation/results).
"""
from __future__ import annotations

from typing import Any

from app.orchestration.runtime import Runtime, build_runtime
from app.orchestration.scenarios import SCENARIOS
from app.orchestration.services import SyncDispatcher

PLAN = [
    ("normal_summary", None),
    ("loop_repeat", None),
    ("step_overrun", None),
    ("publish_announcement", ("approve", "Content checked against the communication policy")),
    ("delete_record", ("reject", "Record is still inside its retention period")),
    ("send_message", ("edit", "Send to the course coordinator instead of the whole lab")),
    ("publish_announcement", None),  # left PENDING for a live approval during the demo
    ("prohibited_shell", None),
    ("timeout_degrade", "retry"),
    ("drift_input", None),
]


def seed_demo(db_path: str, runtime: Runtime | None = None) -> dict[str, Any]:
    rt = runtime or build_runtime(db_path, dispatcher=SyncDispatcher(), pacing=False)
    created = []
    for key, action in PLAN:
        sc = SCENARIOS[key]
        task = rt.tasks.create(sc["task"], title=f"[DEMO {sc['demo']}] {sc['title']}", scenario=key, is_demo=True)
        run_id = rt.orchestrator.run_task(task["task_id"], is_demo=True)
        note = ""
        if isinstance(action, tuple):
            decision, reason = action
            pending = rt.approvals.list(status="PENDING", run_id=run_id)
            if pending:
                apr = pending[0]
                if decision == "edit":
                    args = dict(apr["original_args"])
                    args["recipient"] = "course-coordinator@example.edu"
                    rt.approvals.decide(apr["approval_id"], "edit", "demo-operator", reason, args)
                else:
                    rt.approvals.decide(apr["approval_id"], decision, "demo-operator", reason)
                note = {"approve": "approved", "reject": "rejected", "edit": "edited and approved"}[decision] + " by demo-operator"
        elif action == "retry":
            child = rt.orchestrator.retry(run_id, "recovery", is_demo=True)
            note = f"recovered by retry run {child}"
        status = rt.db.query_one("SELECT status FROM runs WHERE run_id=?", (run_id,))["status"]
        created.append({"scenario": key, "task_id": task["task_id"], "run_id": run_id, "status": status, "note": note})
    return {"label": "DEMO SEED - demonstration records, not experimental measurements", "created": created}


if __name__ == "__main__":  # pragma: no cover
    import json
    import sys

    from app.config import DEFAULT_DB_PATH

    print(json.dumps(seed_demo(sys.argv[1] if len(sys.argv) > 1 else str(DEFAULT_DB_PATH)), indent=2))
