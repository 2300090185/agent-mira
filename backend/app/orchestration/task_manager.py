"""TaskManager: accepts, validates and tracks tasks."""
from __future__ import annotations

import re
from typing import Any

from app.core.clock import Clock
from app.core.util import dumps, loads, new_id, redact_text
from app.orchestration.scenarios import get_scenario
from app.persistence.db import Database

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class TaskValidationError(ValueError):
    def __init__(self, issues: list[str]) -> None:
        super().__init__("; ".join(issues))
        self.issues = issues


def validate_task_text(text: str) -> dict[str, Any]:
    issues: list[str] = []
    warnings: list[str] = []
    if not isinstance(text, str):
        return {"valid": False, "issues": ["task text must be a string"], "warnings": [], "normalized": ""}
    normalized = _CONTROL.sub("", text).strip()
    normalized = re.sub(r"\s+", " ", normalized)
    if len(normalized) < 10:
        issues.append("task text must be at least 10 characters")
    if len(normalized) > 2000:
        issues.append("task text must be at most 2000 characters")
    if normalized and len(re.findall(r"[A-Za-z]", normalized)) < 5:
        issues.append("task text must contain words")
    redacted = redact_text(normalized)
    if redacted != normalized:
        warnings.append("possible secret detected in task text and redacted before storage")
    return {"valid": not issues, "issues": issues, "warnings": warnings, "normalized": redacted}


class TaskManager:
    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock

    def create(self, text: str, title: str | None = None, scenario: str | None = None, is_demo: bool = False,
               created_by: str | None = None) -> dict[str, Any]:
        if scenario and get_scenario(scenario) is None:
            raise TaskValidationError([f"unknown scenario '{scenario}'"])
        validation = validate_task_text(text)
        if not validation["valid"]:
            raise TaskValidationError(validation["issues"])
        task_id = new_id("task")
        normalized = validation["normalized"]
        self.db.insert("tasks", {
            "task_id": task_id,
            "title": (title or normalized[:80]).strip()[:120],
            "text": normalized,
            "scenario": scenario,
            "validation": dumps(validation),
            "is_demo": int(is_demo),
            "created_by": created_by,
            "created_at": self.clock.iso_now(),
        })
        return self.get(task_id)

    def get(self, task_id: str) -> dict[str, Any] | None:
        row = self.db.query_one("SELECT * FROM tasks WHERE task_id=?", (task_id,))
        if row is None:
            return None
        runs = self.db.query("SELECT run_id, status, created_at FROM runs WHERE task_id=? ORDER BY created_at DESC", (task_id,))
        return {**row, "validation": loads(row["validation"], None), "is_demo": bool(row["is_demo"]), "runs": runs}

    def list(self, limit: int = 200) -> list[dict[str, Any]]:
        rows = self.db.query(
            "SELECT t.*, (SELECT status FROM runs r WHERE r.task_id=t.task_id ORDER BY r.created_at DESC LIMIT 1) AS last_status, "
            "(SELECT COUNT(*) FROM runs r WHERE r.task_id=t.task_id) AS run_count "
            "FROM tasks t ORDER BY t.created_at DESC LIMIT ?", (limit,))
        return [{**r, "validation": loads(r["validation"], None), "is_demo": bool(r["is_demo"])} for r in rows]
