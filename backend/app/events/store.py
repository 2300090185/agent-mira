"""Append-only, hash-chained event store."""
from __future__ import annotations

from typing import Any

from app.core.clock import Clock
from app.core.util import canonical_hash, dumps, loads, new_id, redact
from app.events.bus import EventBus
from app.events.models import Event, EventType
from app.persistence.db import Database

GENESIS_HASH = "GENESIS"


def compute_event_hash(body: dict[str, Any]) -> str:
    return canonical_hash(body)


def row_to_event(row: dict[str, Any]) -> Event:
    return Event(
        event_id=row["event_id"],
        event_type=row["event_type"],
        schema_version=row["schema_version"],
        task_id=row["task_id"],
        run_id=row["run_id"],
        agent_id=row["agent_id"],
        timestamp=row["timestamp"],
        sequence=row["sequence"],
        correlation_id=row["correlation_id"],
        causation_id=row["causation_id"],
        status=row["status"],
        payload=loads(row["payload"], {}),
        prev_hash=row["prev_hash"],
        hash=row["hash"],
    )


class EventStore:
    def __init__(self, db: Database, clock: Clock, bus: EventBus | None = None) -> None:
        self.db = db
        self.clock = clock
        self.bus = bus

    def append(
        self,
        *,
        event_type: EventType,
        task_id: str,
        run_id: str,
        agent_id: str | None = None,
        causation_id: str | None = None,
        status: str = "OK",
        payload: dict[str, Any] | None = None,
    ) -> Event:
        with self.db.transaction():
            last = self.db.query_one(
                "SELECT sequence, hash FROM events WHERE run_id=? ORDER BY sequence DESC LIMIT 1", (run_id,)
            )
            body: dict[str, Any] = {
                "event_id": new_id("evt"),
                "event_type": event_type.value,
                "schema_version": "1.0",
                "task_id": task_id,
                "run_id": run_id,
                "agent_id": agent_id,
                "timestamp": self.clock.iso_now(),
                "sequence": (last["sequence"] + 1) if last else 1,
                "correlation_id": run_id,
                "causation_id": causation_id,
                "status": status,
                "payload": loads(dumps(redact(payload or {}))),
                "prev_hash": last["hash"] if last else GENESIS_HASH,
            }
            event = Event(**body, hash=compute_event_hash(body))
            self.db.insert(
                "events",
                {
                    **{k: v for k, v in body.items() if k != "payload"},
                    "payload": dumps(body["payload"]),
                    "hash": event.hash,
                },
            )
            if self.bus is not None:
                bus = self.bus
                self.db.after_commit(lambda: bus.publish(event))
        return event

    def list_for_run(self, run_id: str) -> list[Event]:
        rows = self.db.query("SELECT * FROM events WHERE run_id=? ORDER BY sequence", (run_id,))
        return [row_to_event(r) for r in rows]

    def rows_for_run(self, run_id: str) -> list[dict[str, Any]]:
        return self.db.query("SELECT * FROM events WHERE run_id=? ORDER BY sequence", (run_id,))

    def get(self, event_id: str) -> Event | None:
        row = self.db.query_one("SELECT * FROM events WHERE event_id=?", (event_id,))
        return row_to_event(row) if row else None
