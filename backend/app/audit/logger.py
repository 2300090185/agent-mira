"""AuditLogger: the single write path for run events.

It keeps the causation chain intact: unless told otherwise, each event is caused
by the previous event emitted in the same run context.
"""
from __future__ import annotations

from typing import Any

from app.events.models import Event, EventType
from app.events.store import EventStore
from app.orchestration.state import RunContext


class AuditLogger:
    def __init__(self, store: EventStore) -> None:
        self.store = store

    def emit(
        self,
        ctx: RunContext,
        event_type: EventType,
        agent_id: str | None = None,
        payload: dict[str, Any] | None = None,
        status: str = "OK",
        causation_id: str | None = None,
    ) -> Event:
        event = self.store.append(
            event_type=event_type,
            task_id=ctx.task_id,
            run_id=ctx.run_id,
            agent_id=agent_id,
            causation_id=causation_id or ctx.last_event_id,
            status=status,
            payload=payload,
        )
        ctx.last_event_id = event.event_id
        return event

    def emit_raw(
        self,
        *,
        run_id: str,
        task_id: str,
        event_type: EventType,
        agent_id: str | None,
        causation_id: str | None,
        payload: dict[str, Any],
        status: str = "OK",
    ) -> Event:
        return self.store.append(
            event_type=event_type, task_id=task_id, run_id=run_id, agent_id=agent_id,
            causation_id=causation_id, status=status, payload=payload,
        )
