"""SQLite persistence.

A single connection guarded by a re-entrant lock keeps the single-process demo
simple and safe. The ``events`` table is append-only: SQLite triggers reject any
UPDATE or DELETE, and every event also carries a SHA-256 hash chain so tampering
done outside the application is detectable by the audit verifier.
"""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    task_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    text TEXT NOT NULL,
    scenario TEXT,
    validation TEXT,
    is_demo INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(task_id),
    parent_run_id TEXT,
    status TEXT NOT NULL,
    mode TEXT NOT NULL,
    scenario TEXT,
    config_snapshot TEXT NOT NULL,
    state TEXT NOT NULL,
    counters TEXT NOT NULL,
    termination TEXT,
    result TEXT,
    review_flags TEXT NOT NULL DEFAULT '[]',
    acceptance TEXT,
    drift TEXT,
    audit TEXT,
    error TEXT,
    is_demo INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    started_at TEXT,
    ended_at TEXT,
    compute_ms REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_runs_task ON runs(task_id);

CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    sequence INTEGER NOT NULL,
    event_type TEXT NOT NULL,
    agent_id TEXT,
    timestamp TEXT NOT NULL,
    correlation_id TEXT NOT NULL,
    causation_id TEXT,
    status TEXT NOT NULL,
    payload TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    hash TEXT NOT NULL,
    UNIQUE (run_id, sequence)
);
CREATE INDEX IF NOT EXISTS idx_events_run ON events(run_id, sequence);

CREATE TRIGGER IF NOT EXISTS events_append_only_update BEFORE UPDATE ON events
BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS events_append_only_delete BEFORE DELETE ON events
BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;

CREATE TABLE IF NOT EXISTS approvals (
    approval_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    call_id TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    risk TEXT NOT NULL,
    original_args TEXT NOT NULL,
    final_args TEXT,
    args_summary TEXT NOT NULL,
    requesting_agent TEXT NOT NULL,
    status TEXT NOT NULL,
    decided_by TEXT,
    decided_at TEXT,
    reason TEXT,
    execution_status TEXT,
    execution_result TEXT,
    request_event_id TEXT,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_approvals_status ON approvals(status);

CREATE TABLE IF NOT EXISTS tool_executions (
    execution_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    call_id TEXT NOT NULL,
    approval_id TEXT UNIQUE,
    agent_id TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    risk TEXT NOT NULL,
    args TEXT NOT NULL,
    status TEXT NOT NULL,
    result TEXT,
    error TEXT,
    sanctioned INTEGER,
    started_at TEXT NOT NULL,
    duration_ms REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_exec_run ON tool_executions(run_id);

CREATE TABLE IF NOT EXISTS outbox (
    outbox_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS drafts (
    draft_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS config_changes (
    change_id TEXT PRIMARY KEY,
    actor TEXT NOT NULL,
    before TEXT NOT NULL,
    after TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notifications (
    notification_id TEXT PRIMARY KEY,
    run_id TEXT,
    kind TEXT NOT NULL,
    severity TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at TEXT NOT NULL,
    read INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS recovery_records (
    recovery_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    failure_type TEXT NOT NULL,
    fixture_id TEXT,
    precondition TEXT NOT NULL,
    config_version TEXT NOT NULL,
    expected TEXT NOT NULL,
    observed TEXT NOT NULL,
    evidence TEXT NOT NULL,
    recovery_action TEXT,
    recovery_run_id TEXT,
    detected_at TEXT NOT NULL,
    recovered_at TEXT,
    recovery_seconds REAL,
    residual_limitation TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS evaluations (
    evaluation_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    summary TEXT NOT NULL,
    results_path TEXT
);

-- ---------------------------------------------------------------- platform: accounts
CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    organisation TEXT,
    role TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    password_salt TEXT NOT NULL,
    is_demo INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    last_login_at TEXT
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(user_id),
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked INTEGER NOT NULL DEFAULT 0
);

-- ---------------------------------------------------------------- platform: talk to an expert
CREATE TABLE IF NOT EXISTS consultations (
    consultation_id TEXT PRIMARY KEY,
    reference TEXT NOT NULL UNIQUE,
    user_id TEXT,
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    phone TEXT,
    organisation TEXT,
    service TEXT NOT NULL,
    preferred_contact TEXT NOT NULL,
    preferred_time TEXT,
    message TEXT NOT NULL,
    status TEXT NOT NULL,
    assigned_to TEXT,
    notes TEXT NOT NULL DEFAULT '[]',
    is_demo INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_consultations_status ON consultations(status);

-- ---------------------------------------------------------------- platform: Google sign-in (OAuth state, single use)
CREATE TABLE IF NOT EXISTS oauth_states (
    state TEXT PRIMARY KEY,
    code_verifier TEXT NOT NULL,
    next_path TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

# Columns added after the first release; applied to existing databases on startup.
MIGRATIONS = [("tasks", "created_by", "TEXT"), ("users", "google_sub", "TEXT")]
POST_MIGRATION = "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_google_sub ON users(google_sub) WHERE google_sub IS NOT NULL;"


class Database:
    def __init__(self, path: str | Path = ":memory:") -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self._tx_depth = 0
        self._after_commit: list[Callable[[], None]] = []
        with self.lock:
            self._conn.execute("PRAGMA foreign_keys=ON")
            if self.path != ":memory:":
                self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.executescript(SCHEMA)
            for table, column, ctype in MIGRATIONS:
                cols = {r[1] for r in self._conn.execute(f"PRAGMA table_info({table})").fetchall()}
                if column not in cols:
                    self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ctype}")
            self._conn.executescript(POST_MIGRATION)

    # ------------------------------------------------------------------ basic access
    def execute(self, sql: str, params: tuple | list = ()) -> int:
        with self.lock:
            return self._conn.execute(sql, params).rowcount

    def query(self, sql: str, params: tuple | list = ()) -> list[dict[str, Any]]:
        with self.lock:
            return [dict(row) for row in self._conn.execute(sql, params).fetchall()]

    def query_one(self, sql: str, params: tuple | list = ()) -> dict[str, Any] | None:
        with self.lock:
            row = self._conn.execute(sql, params).fetchone()
            return dict(row) if row else None

    def scalar(self, sql: str, params: tuple | list = ()) -> Any:
        with self.lock:
            row = self._conn.execute(sql, params).fetchone()
            return row[0] if row else None

    def insert(self, table: str, values: dict[str, Any]) -> None:
        cols = ", ".join(values)
        marks = ", ".join("?" for _ in values)
        self.execute(f"INSERT INTO {table} ({cols}) VALUES ({marks})", tuple(values.values()))

    def executescript_unsafe(self, script: str) -> None:
        """Used only by tamper-detection tests to simulate out-of-band database edits."""
        with self.lock:
            self._conn.executescript(script)

    # ------------------------------------------------------------------ transactions
    @contextmanager
    def transaction(self) -> Iterator["Database"]:
        with self.lock:
            outer = self._tx_depth == 0
            if outer:
                self._conn.execute("BEGIN IMMEDIATE")
            self._tx_depth += 1
            try:
                yield self
            except BaseException:
                self._tx_depth -= 1
                if outer:
                    self._conn.execute("ROLLBACK")
                    self._after_commit.clear()
                raise
            self._tx_depth -= 1
            if outer:
                self._conn.execute("COMMIT")
                callbacks, self._after_commit = self._after_commit, []
        if outer:
            for callback in callbacks:
                callback()

    def after_commit(self, callback: Callable[[], None]) -> None:
        """Run ``callback`` after the outermost transaction commits (or now, if none)."""
        with self.lock:
            if self._tx_depth > 0:
                self._after_commit.append(callback)
                return
        callback()

    def close(self) -> None:
        with self.lock:
            self._conn.close()
