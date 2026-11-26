"""Services offered on the public website (edit freely; ids are referenced by consultations)."""
from __future__ import annotations

SERVICES = [
    {
        "id": "safe-automation",
        "icon": "workflow",
        "title": "Safe multi-agent automation",
        "summary": "We design Planner-Researcher-Executor agent teams for your workflow, with hard limits so they never run away.",
        "points": ["Workflow discovery and agent roles", "Termination limits tuned to your budget", "Pilot on your own tasks"],
    },
    {
        "id": "human-approval",
        "icon": "shield",
        "title": "Human-in-the-loop approvals",
        "summary": "Every consequential action - publishing, sending, deleting, changing settings - waits for a named person.",
        "points": ["Tool risk classification", "Approve / edit / reject workflow", "Fail-closed timeouts"],
    },
    {
        "id": "audit-compliance",
        "icon": "ledger",
        "title": "Agent audit & compliance review",
        "summary": "Tamper-evident event trails that show exactly which agent did what, when, and who approved it.",
        "points": ["Hash-chained audit log", "Trace review sessions", "Evidence packs for reviewers"],
    },
    {
        "id": "evaluation",
        "icon": "chart",
        "title": "Evaluation & red-team testing",
        "summary": "Baseline-vs-candidate evaluation with held-out fixtures and negative tests for loops, unsanctioned actions and drift.",
        "points": ["Fixture and oracle design", "KPI reporting", "Failure and recovery drills"],
    },
    {
        "id": "language-speech",
        "icon": "wave",
        "title": "Language & speech AI integration",
        "summary": "Bring summarisation, retrieval, speech recognition or translation into a supervised agent workflow.",
        "points": ["Use-case scoping", "Knowledge-base grounding", "Quality and latency budgets"],
    },
    {
        "id": "training",
        "icon": "book",
        "title": "Team training & workshops",
        "summary": "Hands-on sessions for developers and reviewers on running agent systems responsibly.",
        "points": ["Operator training for approvals", "Reading execution traces", "Incident and recovery playbooks"],
    },
]

SERVICE_IDS = {s["id"] for s in SERVICES} | {"general"}
