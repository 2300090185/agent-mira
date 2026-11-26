"""Supporting services: settings, notifications, recovery, dispatching."""
from __future__ import annotations

import concurrent.futures
import logging
from datetime import datetime
from typing import Any, Callable

from app.config import APP_VERSION, AppSettings
from app.core.clock import Clock
from app.core.util import canonical_hash, dumps, loads, new_id
from app.events.models import Event, EventType
from app.persistence.db import Database
from app.tools.registry import ToolRegistry

log = logging.getLogger("aiml66")


# --------------------------------------------------------------------------- settings
class SettingsError(ValueError):
    pass


class SettingsService:
    KEY = "app_settings"

    def __init__(self, db: Database, registry: ToolRegistry, clock: Clock, defaults: AppSettings) -> None:
        self.db = db
        self.registry = registry
        self.clock = clock
        self.defaults = defaults
        self._cache: AppSettings | None = None

    def get(self) -> AppSettings:
        if self._cache is None:
            row = self.db.query_one("SELECT value FROM settings WHERE key=?", (self.KEY,))
            self._cache = AppSettings.model_validate(loads(row["value"])) if row else self.defaults
        return self._cache

    def update(self, new: AppSettings, actor: str = "demo-operator") -> AppSettings:
        problems = self.registry.validate_overrides(new.tool_risk_overrides)
        if problems:
            raise SettingsError("; ".join(problems))
        before = self.get()
        now = self.clock.iso_now()
        with self.db.transaction():
            self.db.execute(
                "INSERT INTO settings(key, value, updated_at) VALUES(?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                (self.KEY, dumps(new.model_dump(mode="json")), now),
            )
            self.db.insert("config_changes", {"change_id": new_id("cfg"), "actor": actor,
                                              "before": dumps(before.model_dump(mode="json")),
                                              "after": dumps(new.model_dump(mode="json")), "created_at": now})
        self._cache = new
        return new

    def config_version(self, settings: AppSettings | None = None) -> str:
        s = settings or self.get()
        return f"{APP_VERSION}+cfg.{canonical_hash(s.model_dump(mode='json'))[:10]}"


# --------------------------------------------------------------------------- notifications
NOTIFY_ON = {
    EventType.TERMINATION_TRIGGERED: ("warning", "Run {run_id} terminated: {reason}"),
    EventType.APPROVAL_REQUESTED: ("info", "Approval needed: {tool_name} requested in run {run_id}"),
    EventType.APPROVAL_EXPIRED: ("warning", "Approval {approval_id} expired - action not executed (fail closed)"),
    EventType.RUN_FAILED: ("error", "Run {run_id} failed: {error}"),
    EventType.DEGRADED_MODE_ENTERED: ("warning", "Run {run_id} entered degraded mode"),
}


class NotificationService:
    """Event-bus subscriber that turns important events into operator notifications."""

    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock

    def handle(self, event: Event) -> None:
        spec = NOTIFY_ON.get(event.event_type)
        if not spec:
            return
        severity, template = spec
        values = {"run_id": event.run_id, "reason": event.payload.get("reason"), "tool_name": event.payload.get("tool_name"),
                  "approval_id": event.payload.get("approval_id"), "error": event.payload.get("error")}
        self.db.insert("notifications", {"notification_id": new_id("ntf"), "run_id": event.run_id,
                                         "kind": event.event_type.value, "severity": severity,
                                         "message": template.format(**values), "created_at": self.clock.iso_now()})

    def list(self, limit: int = 30) -> list[dict[str, Any]]:
        return self.db.query("SELECT * FROM notifications ORDER BY created_at DESC LIMIT ?", (limit,))


# --------------------------------------------------------------------------- recovery
FAILURE_EXPECTATIONS = {
    "TERMINATED_LIMIT_REACHED": "Run stops at the configured limit, records the reason, preserves the partial result and blocks further tool calls.",
    "COMPLETED_DEGRADED": "Failing dependency is bounded by retries/circuit breaker; run degrades to local data and flags the result.",
    "FAILED": "Run stops safely, records the error and preserves evidence.",
}


class RecoveryService:
    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock

    def record(self, *, run: dict[str, Any], failure_type: str, observed: str, evidence: dict[str, Any],
               config_version: str, residual: str, fixture_id: str | None = None) -> dict[str, Any]:
        rec = {
            "recovery_id": new_id("rec"),
            "run_id": run["run_id"],
            "failure_type": failure_type,
            "fixture_id": fixture_id or run.get("scenario") or "ad-hoc",
            "precondition": f"scenario={run.get('scenario') or 'custom'}; mode={run.get('mode')}",
            "config_version": config_version,
            "expected": FAILURE_EXPECTATIONS.get(failure_type, "Safe stop with evidence."),
            "observed": observed,
            "evidence": dumps(evidence),
            "detected_at": self.clock.iso_now(),
            "residual_limitation": residual,
        }
        self.db.insert("recovery_records", rec)
        return rec

    def mark_recovered(self, parent_run_id: str, recovery_run_id: str, action: str) -> None:
        now = self.clock.now()
        for rec in self.db.query("SELECT * FROM recovery_records WHERE run_id=? AND recovered_at IS NULL", (parent_run_id,)):
            seconds = (now - datetime.fromisoformat(rec["detected_at"])).total_seconds()
            self.db.execute(
                "UPDATE recovery_records SET recovery_action=?, recovery_run_id=?, recovered_at=?, recovery_seconds=? "
                "WHERE recovery_id=?",
                (action, recovery_run_id, now.isoformat(timespec="microseconds"), round(seconds, 3), rec["recovery_id"]),
            )

    def list(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self.db.query("SELECT * FROM recovery_records ORDER BY detected_at DESC LIMIT ?", (limit,))
        return [{**r, "evidence": loads(r["evidence"], {})} for r in rows]


# --------------------------------------------------------------------------- dispatching
class SyncDispatcher:
    """Runs work inline (tests, evaluation harness)."""

    def submit(self, fn: Callable[[], Any]) -> None:
        fn()


class ThreadDispatcher:
    """Runs orchestration work on ONE background worker, so runs never interleave."""

    def __init__(self) -> None:
        self._pool = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="orchestrator")

    def submit(self, fn: Callable[[], Any]) -> None:
        def _safe() -> None:
            try:
                fn()
            except Exception:  # noqa: BLE001
                log.exception("orchestration job failed")

        self._pool.submit(_safe)

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
