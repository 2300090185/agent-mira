"""Seed clearly labelled demo records (is_demo = 1, titles prefixed "[DEMO]").

Creates demo accounts (one per role), sample "talk to an expert" requests at
different stages, and real executions of the demo scenarios plus extra custom
tasks. All of it is demonstration data, not experimental measurements; research
KPIs come only from the evaluation harness (evaluation/results).

Demo account passwords are listed here and in docs/DEMO_ACCOUNTS.md. They are for
local demos only. A public deployment must set AIML66_ADMIN_PASSWORD, which
replaces the published admin password (see docs/DEPLOYMENT.md).
"""
from __future__ import annotations

import os
from datetime import timedelta
from typing import Any

from app.orchestration.runtime import Runtime, build_runtime
from app.orchestration.scenarios import SCENARIOS
from app.orchestration.services import SyncDispatcher
from app.platform.consultations import ConsultationCreate

DEMO_USERS = [
    {"email": "admin@agentmira.example", "password": "Admin@2026", "role": "admin",
     "full_name": "Platform Admin", "organisation": "Agent Mira (demo)"},
    {"email": "expert.asha@agentmira.example", "password": "Expert@2026", "role": "expert",
     "full_name": "Asha Menon", "organisation": "Agent Mira (demo)"},
    {"email": "expert.vikram@agentmira.example", "password": "Expert@2026", "role": "expert",
     "full_name": "Vikram Rao", "organisation": "Agent Mira (demo)"},
    {"email": "client.priya@campus.example", "password": "Client@2026", "role": "client",
     "full_name": "Priya Sharma", "organisation": "Campus Communications Office (demo)"},
    {"email": "client.arjun@startup.example", "password": "Client@2026", "role": "client",
     "full_name": "Arjun Patel", "organisation": "VoiceDesk Labs (demo)"},
]

# (scenario, action, created_by email)
PLAN = [
    ("normal_summary", None, "client.priya@campus.example"),
    ("loop_repeat", None, "client.arjun@startup.example"),
    ("step_overrun", None, "expert.vikram@agentmira.example"),
    ("tool_call_flood", None, "expert.vikram@agentmira.example"),
    ("publish_announcement", ("approve", "Content checked against the communication policy"), "client.priya@campus.example"),
    ("delete_record", ("reject", "Record is still inside its retention period"), "client.arjun@startup.example"),
    ("send_message", ("edit", "Send to the course coordinator instead of the whole lab"), "client.priya@campus.example"),
    ("publish_announcement", None, "client.priya@campus.example"),  # left PENDING for a live approval
    ("prohibited_shell", None, "client.arjun@startup.example"),
    ("timeout_degrade", "retry", "expert.asha@agentmira.example"),
    ("flaky_tool_loop", None, "expert.asha@agentmira.example"),
    ("token_budget", None, "client.arjun@startup.example"),
    ("drift_input", None, "client.priya@campus.example"),
]

# Extra custom tasks (no fault injection) to make the workspace look lived-in.
EXTRA_TASKS = [
    ("Research retrieval-augmented generation and prepare a structured summary for the lab wiki.", None, "client.arjun@startup.example"),
    ("Prepare a structured summary of sentiment analysis challenges such as sarcasm and negation.", None, "client.priya@campus.example"),
    ("Summarise speech recognition evaluation metrics and send the summary to speech-lab@campus.example.", ("approve", "Recipient list verified"), "client.arjun@startup.example"),
    ("Summarise configuration change management and enable maintenance mode setting for the weekend.", ("approve", "Maintenance window agreed with IT"), "expert.vikram@agentmira.example"),
    ("Check data retention guidance and delete expired archive record REC-7788.", ("approve", "Retention period has ended"), "client.priya@campus.example"),
    ("Prepare a structured summary of accessibility and live captioning for diverse accents.", None, "client.priya@campus.example"),
    ("Summarise tokenisation and text preprocessing and send the notes to nlp-group@startup.example.", None, "client.arjun@startup.example"),  # left PENDING
    ("Prepare a structured summary of observability and tracing for debugging agent systems.", None, "expert.asha@agentmira.example"),
]

CONSULTATIONS = [
    {"days_ago": 6, "status": "CLOSED", "assigned": "Asha Menon", "data": {
        "name": "Meera Joshi", "email": "meera.joshi@college.example", "organisation": "College IT Services (demo)",
        "service": "human-approval", "preferred_contact": "video", "preferred_time": "Weekday afternoons",
        "message": "We want agents to draft student notices but a staff member must approve before anything is published."},
     "notes": ["Called on Monday, walked through the approval workflow.", "Sent proposal for a two-week pilot. Closed - pilot agreed."]},
    {"days_ago": 4, "status": "SCHEDULED", "assigned": "Vikram Rao", "data": {
        "name": "Rahul Verma", "email": "rahul.verma@fintech.example", "phone": "+91 90000 11111",
        "organisation": "LedgerLite (demo)", "service": "audit-compliance", "preferred_contact": "phone",
        "preferred_time": "Tomorrow 11:00", "message": "Our auditors need to see which agent changed which record and who approved it."},
     "notes": ["Spoke briefly - interested in hash-chained audit trail.", "Demo call scheduled for 11:00 tomorrow."]},
    {"days_ago": 3, "status": "CONTACTED", "assigned": "Asha Menon", "data": {
        "name": "Arjun Patel", "email": "client.arjun@startup.example", "organisation": "VoiceDesk Labs (demo)",
        "service": "language-speech", "preferred_contact": "email",
        "message": "We run speech transcription and want an agent to summarise calls, with limits on cost per call."},
     "notes": ["Replied by email with questions about call volume."]},
    {"days_ago": 2, "status": "NEW", "assigned": None, "data": {
        "name": "Fatima Khan", "email": "fatima.khan@ngo.example", "organisation": "Open Learning NGO (demo)",
        "service": "training", "preferred_contact": "email",
        "message": "Could you run a half-day workshop for our volunteers on reviewing AI agent actions safely?"}, "notes": []},
    {"days_ago": 1, "status": "NEW", "assigned": None, "data": {
        "name": "Priya Sharma", "email": "client.priya@campus.example", "organisation": "Campus Communications Office (demo)",
        "service": "safe-automation", "preferred_contact": "video", "preferred_time": "Friday morning",
        "message": "Our announcement agent sometimes keeps searching forever. We need help tuning termination limits."}, "notes": []},
    {"days_ago": 1, "status": "CONTACTED", "assigned": "Vikram Rao", "data": {
        "name": "Daniel Thomas", "email": "daniel.thomas@retail.example", "phone": "+91 90000 22222",
        "organisation": "ShopLane (demo)", "service": "evaluation", "preferred_contact": "phone",
        "message": "Before launch we need evidence that our support agents cannot issue refunds without a human."},
     "notes": ["Left voicemail; will try again at 4 pm."]},
    {"days_ago": 0, "status": "NEW", "assigned": None, "data": {
        "name": "Lakshmi Iyer", "email": "lakshmi.iyer@hospital.example", "organisation": "City Clinic (demo)",
        "service": "general", "preferred_contact": "email",
        "message": "We are exploring agents for appointment reminders and want to understand what oversight is needed."}, "notes": []},
]


def demo_password(user: dict[str, Any]) -> str:
    """A public deployment locks the admin account: AIML66_ADMIN_PASSWORD replaces its published password."""
    override = os.environ.get("AIML66_ADMIN_PASSWORD", "").strip()
    return override if user["role"] == "admin" and override else user["password"]


def _seed_users(rt: Runtime) -> dict[str, dict[str, Any]]:
    users = {}
    for u in DEMO_USERS:
        users[u["email"]] = rt.auth.ensure_user(email=u["email"], password=demo_password(u), full_name=u["full_name"],
                                                organisation=u["organisation"], role=u["role"], is_demo=True)
    return users


def _seed_consultations(rt: Runtime, users: dict[str, dict[str, Any]]) -> int:
    if rt.db.scalar("SELECT COUNT(*) FROM consultations WHERE is_demo=1"):
        return 0
    experts = {u["full_name"]: u for u in users.values()}
    now = rt.clock.now()
    for item in sorted(CONSULTATIONS, key=lambda c: -c["days_ago"]):
        created = (now - timedelta(days=item["days_ago"], hours=2)).isoformat(timespec="microseconds")
        owner = users.get(item["data"]["email"])
        row = rt.consultations.create(ConsultationCreate(consent=True, **item["data"]), user=owner, is_demo=True,
                                      status=item["status"], created_at=created)
        if item["assigned"]:
            notes = [{"at": created, "by": item["assigned"], "text": "Assigned to me"}]
            notes += [{"at": created, "by": item["assigned"], "text": t} for t in item["notes"]]
            from app.core.util import dumps
            rt.db.execute("UPDATE consultations SET assigned_to=?, notes=? WHERE consultation_id=?",
                          (experts[item["assigned"]]["full_name"], dumps(notes), row["consultation_id"]))
    return len(CONSULTATIONS)


def _decide(rt: Runtime, run_id: str, action: tuple[str, str], users: dict[str, dict[str, Any]]) -> str:
    decision, reason = action
    pending = rt.approvals.list(status="PENDING", run_id=run_id)
    if not pending:
        return ""
    apr = pending[0]
    actor = users["expert.asha@agentmira.example"]["full_name"]
    if decision == "edit":
        args = dict(apr["original_args"])
        args["recipient"] = "course-coordinator@campus.example"
        rt.approvals.decide(apr["approval_id"], "edit", actor, reason, args)
    else:
        rt.approvals.decide(apr["approval_id"], decision, actor, reason)
    return {"approve": "approved", "reject": "rejected", "edit": "edited and approved"}[decision] + f" by {actor}"


def seed_demo(db_path: str, runtime: Runtime | None = None) -> dict[str, Any]:
    rt = runtime or build_runtime(db_path, dispatcher=SyncDispatcher(), pacing=False)
    users = _seed_users(rt)
    consultations = _seed_consultations(rt, users)
    created = []
    for key, action, owner in PLAN:
        sc = SCENARIOS[key]
        task = rt.tasks.create(sc["task"], title=f"[DEMO {sc['demo']}] {sc['title']}", scenario=key, is_demo=True,
                               created_by=users[owner]["user_id"])
        run_id = rt.orchestrator.run_task(task["task_id"], is_demo=True)
        note = ""
        if isinstance(action, tuple):
            note = _decide(rt, run_id, action, users)
        elif action == "retry":
            child = rt.orchestrator.retry(run_id, "recovery", is_demo=True)
            note = f"recovered by retry run {child}"
        status = rt.db.query_one("SELECT status FROM runs WHERE run_id=?", (run_id,))["status"]
        created.append({"scenario": key, "task_id": task["task_id"], "run_id": run_id, "status": status, "note": note})
    for text, action, owner in EXTRA_TASKS:
        task = rt.tasks.create(text, title=f"[DEMO] {text[:70]}", is_demo=True, created_by=users[owner]["user_id"])
        run_id = rt.orchestrator.run_task(task["task_id"], is_demo=True)
        note = _decide(rt, run_id, action, users) if action else ""
        status = rt.db.query_one("SELECT status FROM runs WHERE run_id=?", (run_id,))["status"]
        created.append({"scenario": "custom", "task_id": task["task_id"], "run_id": run_id, "status": status, "note": note})
    return {
        "label": "DEMO SEED - demonstration records, not experimental measurements",
        "accounts": [{"email": u["email"], "role": u["role"]} for u in DEMO_USERS],
        "consultations_created": consultations,
        "created": created,
    }


if __name__ == "__main__":  # pragma: no cover
    import json
    import sys

    from app.config import DEFAULT_DB_PATH

    print(json.dumps(seed_demo(sys.argv[1] if len(sys.argv) > 1 else str(DEFAULT_DB_PATH)), indent=2))
