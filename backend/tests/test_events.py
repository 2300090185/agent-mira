"""Unit tests: event schema, correlation/causation, persistence and tamper evidence."""
import sqlite3

import pytest
from pydantic import ValidationError

from app.core.clock import SimulatedClock
from app.events.bus import EventBus
from app.events.models import Event, EventType
from app.events.store import EventStore
from app.persistence.db import Database

from conftest import NORMAL_TASK, run


def _valid_event(**kw):
    base = dict(event_id="evt_123456", event_type="RUN_CREATED", task_id="task_1", run_id="run_1",
                timestamp="2026-01-01T00:00:00+00:00", sequence=1, correlation_id="run_1",
                prev_hash="GENESIS", hash="a" * 64)
    base.update(kw)
    return Event(**base)


def test_event_schema_accepts_valid_event():
    e = _valid_event()
    assert e.event_type is EventType.RUN_CREATED and e.schema_version == "1.0"


@pytest.mark.parametrize("bad", [
    {"event_type": "NOT_A_TYPE"},
    {"timestamp": "yesterday"},
    {"sequence": 0},
    {"status": "MAYBE"},
    {"unexpected_field": 1},
    {"hash": "short"},
])
def test_event_schema_rejects_invalid(bad):
    with pytest.raises(ValidationError):
        _valid_event(**bad)


def test_event_is_immutable():
    e = _valid_event()
    with pytest.raises(ValidationError):
        e.status = "ERROR"


def test_store_assigns_sequence_correlation_and_hash_chain():
    db = Database(":memory:")
    store = EventStore(db, SimulatedClock(), EventBus())
    first = store.append(event_type=EventType.RUN_CREATED, task_id="task_1", run_id="run_1")
    second = store.append(event_type=EventType.RUN_STARTED, task_id="task_1", run_id="run_1", causation_id=first.event_id)
    assert (first.sequence, second.sequence) == (1, 2)
    assert first.correlation_id == second.correlation_id == "run_1"
    assert first.prev_hash == "GENESIS" and second.prev_hash == first.hash
    assert second.causation_id == first.event_id


def test_events_are_published_on_bus_after_commit():
    db = Database(":memory:")
    bus = EventBus()
    seen = []
    bus.subscribe("RUN_CREATED", seen.append)
    EventStore(db, SimulatedClock(), bus).append(event_type=EventType.RUN_CREATED, task_id="t_1", run_id="r_1")
    assert len(seen) == 1


def test_failing_subscriber_does_not_break_producer():
    db = Database(":memory:")
    bus = EventBus()
    bus.subscribe("*", lambda e: 1 / 0)
    EventStore(db, SimulatedClock(), bus).append(event_type=EventType.RUN_CREATED, task_id="t_1", run_id="r_1")
    assert bus.delivery_failures == 1


def test_events_table_is_append_only():
    db = Database(":memory:")
    EventStore(db, SimulatedClock()).append(event_type=EventType.RUN_CREATED, task_id="t_1", run_id="r_1")
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("UPDATE events SET status='ERROR'")
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("DELETE FROM events")


def test_audit_events_persist_and_full_run_verifies(rt):
    run_id, trace = run(rt, NORMAL_TASK)
    events = trace["events"]
    assert events[0]["event_type"] == "RUN_CREATED" and events[-1]["event_type"] == "RUN_COMPLETED"
    assert all(e["correlation_id"] == run_id for e in events)
    assert all(e["causation_id"] for e in events[1:])
    assert trace["audit_verification"]["complete"] is True


def test_secrets_are_redacted_from_events(rt):
    task = rt.tasks.create("Research audit logging and prepare a summary; api password: hunter2secret sk-abcdefghijklmnop1234")
    assert "hunter2secret" not in task["text"] and "sk-abcdefghijklmnop1234" not in task["text"]
    run_id = rt.orchestrator.run_task(task["task_id"])
    dump = str(rt.trace.events(run_id))
    assert "hunter2secret" not in dump and "sk-abcdefghijklmnop1234" not in dump
