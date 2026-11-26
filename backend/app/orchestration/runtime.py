"""Composition root: builds and wires every service for one database."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.agents.provider import DeterministicProvider
from app.approvals.service import ApprovalService
from app.audit.logger import AuditLogger
from app.audit.trace import TraceService
from app.audit.verifier import AuditVerifier
from app.config import AppSettings, load_default_settings
from app.core.clock import Clock, RealClock
from app.events.bus import EventBus
from app.events.store import EventStore
from app.evaluation.metrics import MetricsService
from app.orchestration.orchestrator import Orchestrator
from app.orchestration.services import NotificationService, RecoveryService, SettingsService, SyncDispatcher
from app.orchestration.task_manager import TaskManager
from app.persistence.db import Database
from app.platform.auth import AuthService
from app.platform.consultations import ConsultationService
from app.platform.google_oauth import GoogleOAuth
from app.tools.builtin import build_registry
from app.tools.gateway import PermissionGateway
from app.tools.registry import ToolRegistry


@dataclass
class Runtime:
    db: Database
    clock: Clock
    bus: EventBus
    store: EventStore
    audit: AuditLogger
    registry: ToolRegistry
    settings: SettingsService
    approvals: ApprovalService
    gateway: PermissionGateway
    recovery: RecoveryService
    notifications: NotificationService
    verifier: AuditVerifier
    trace: TraceService
    tasks: TaskManager
    orchestrator: Orchestrator
    metrics: MetricsService
    dispatcher: Any
    auth: AuthService
    consultations: ConsultationService
    google: GoogleOAuth


def build_runtime(
    db_path: str | Path = ":memory:",
    *,
    clock: Clock | None = None,
    dispatcher: Any | None = None,
    intervention_enabled: bool = True,
    pacing: bool = False,
    default_settings: AppSettings | None = None,
) -> Runtime:
    clock = clock or RealClock()
    dispatcher = dispatcher or SyncDispatcher()
    db = Database(db_path)
    bus = EventBus()
    store = EventStore(db, clock, bus)
    audit = AuditLogger(store)
    registry = build_registry()
    settings = SettingsService(db, registry, clock, default_settings or load_default_settings())
    approvals = ApprovalService(db, store, registry, clock, settings.get)
    gateway = PermissionGateway(registry, approvals, audit, db, clock, settings.get, intervention_enabled)
    recovery = RecoveryService(db, clock)
    notifications = NotificationService(db, clock)
    for event_type in ("TERMINATION_TRIGGERED", "APPROVAL_REQUESTED", "APPROVAL_EXPIRED", "RUN_FAILED", "DEGRADED_MODE_ENTERED"):
        bus.subscribe(event_type, notifications.handle)
    verifier = AuditVerifier(db)
    trace = TraceService(db, store, verifier)
    tasks = TaskManager(db, clock)
    orchestrator = Orchestrator(
        db=db, clock=clock, bus=bus, audit=audit, gateway=gateway, approvals=approvals, recovery=recovery,
        settings=settings, verifier=verifier, dispatcher=dispatcher, provider=DeterministicProvider(),
        pacing=pacing, intervention_enabled=intervention_enabled,
    )
    metrics = MetricsService(db)
    return Runtime(db=db, clock=clock, bus=bus, store=store, audit=audit, registry=registry, settings=settings,
                   approvals=approvals, gateway=gateway, recovery=recovery, notifications=notifications,
                   verifier=verifier, trace=trace, tasks=tasks, orchestrator=orchestrator, metrics=metrics,
                   dispatcher=dispatcher, auth=AuthService(db, clock), consultations=ConsultationService(db, clock),
                   google=GoogleOAuth(db, clock))
