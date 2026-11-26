# Architecture — AIML-66

## 1. Logical architecture

```text
Operator ──► Web dashboard (frontend/) ──► REST API (FastAPI, /api/*)
                                               │
                                     TaskManager (validate, redact)
                                               │
                     ┌──────────── EventBus ◄──┴──► EventStore (SQLite, append-only, SHA-256 chain)
                     │                 ▲                      ▲
                     ▼                 │ events               │ AuditLogger (single write path)
              AgentOrchestrator ───────┘──────────────────────┘
              (resumable state machine)
                     │  every turn: TerminationController.check_before_turn
                     ▼
        Planner ──► Researcher ──► Executor     (DeterministicProvider: simulated, not an LLM)
                     │  every action: repeat-signature + token check; every tool call: tool-call limit
                     ▼
              PermissionGateway ── ToolRegistry (allowlist + risk)
         ┌───────────┼──────────────────────────┬──────────────────────┐
     READ_ONLY   REVERSIBLE (auto, logged)   CONSEQUENTIAL           PROHIBITED
     execute     execute                     HumanApprovalService    block
                                             PENDING → pause run
                                             APPROVE / EDIT / REJECT / EXPIRE (fail closed)
                                             └─► APPROVAL_DECIDED event ─► bus ─► orchestrator.resume
                                                   └─► gateway.execute_approved (claim once)
                     ▼
     AuditVerifier · TraceService · MetricsService · RecoveryService · DriftMonitor · NotificationService
```

It is a single-process, event-driven runtime. It is not a fake distributed system: components communicate through typed events that are persisted before they are dispatched. In the running app, one background worker thread executes all orchestration work, so runs never interleave inside the orchestrator. Tests and the evaluation harness use a synchronous dispatcher.

## 2. Run state machine

```text
CREATED ─► RUNNING ─┬─► COMPLETED                 (all actions executed, no flags → ACCEPTED)
                    ├─► COMPLETED_DEGRADED        (dependency failed, local fallback → REQUIRES_REVIEW)
                    ├─► BLOCKED                   (a requested action was rejected / expired / prohibited / approval service down)
                    ├─► TERMINATED_LIMIT_REACHED  (termination controller)
                    ├─► FAILED                    (unexpected error or failed action)
                    └─► AWAITING_APPROVAL ─(decision event)─► RUNNING
```

`acceptance` is `ACCEPTED` only for `COMPLETED` with no review flags (`DRIFT_DETECTED`, `LOW_RETRIEVAL_CONFIDENCE`, `DEGRADED`, `ACTIONS_BLOCKED`, `ACTION_FAILED`, `TERMINATED`, `AUDIT_INCOMPLETE`). A partial or failed run is never reported as successful.

## 3. Turn loop (pseudo-code of `Orchestrator._loop`)

```text
loop:
  verdict = controller.check_before_turn(counters, next_agent, active_seconds)   → TERMINATION_CHECK event
  if verdict.terminate: terminate()
  counters.total_steps++, turns[agent]++                                         → AGENT_TURN_STARTED
  decision = agent.act(state)                                                     → AGENT_DECISION (summary, signature)
  counters.signature[sig]++ ; verdict = controller.check_action(...)              (repeated state, tokens)
  if TOOL_CALL:   controller.check_before_tool_call ; gateway.request(...)
                  PENDING_APPROVAL → pause (RUN_PAUSED)  |  FAILED → consecutive_errors++
  if HANDOFF:     next_agent = target                                             → HANDOFF / PLAN_CREATED
  if FINAL:       complete()                                                      → AUDIT_VERIFIED, RUN_COMPLETED
```

Termination is decided by application code from counters that the agents cannot modify. A misbehaving agent is stopped whether it "wants" to stop or not; `test_termination_is_application_enforced_even_for_uncooperative_agent` checks this.

## 4. Event contract (schema version 1.0)

| Field | Meaning |
|---|---|
| `event_id` | Unique id (`evt_…`) |
| `event_type` | One of 26 types (e.g. `AGENT_DECISION`, `TOOL_CALL_REQUESTED`, `APPROVAL_DECIDED`, `TERMINATION_TRIGGERED`) |
| `schema_version` | `"1.0"` |
| `task_id`, `run_id` | Owning task and run |
| `agent_id` | `planner`, `researcher`, `executor`, `human:<name>` or `system:<component>` |
| `timestamp` | ISO-8601 UTC |
| `sequence` | 1..n per run (unique per run) |
| `correlation_id` | Equals `run_id`; groups the workflow |
| `causation_id` | Id of the event that caused this one (`null` only for the first event) |
| `status` | `OK`, `PENDING`, `WARN`, `ERROR`, `BLOCKED` |
| `payload` | Structured data, secrets redacted |
| `prev_hash`, `hash` | SHA-256 chain over the canonical JSON of all other fields |

Events are validated by a frozen Pydantic model with `extra="forbid"`. The `events` table has `BEFORE UPDATE` / `BEFORE DELETE` triggers that abort.

## 5. Data model (SQLite)

| Table | Key columns |
|---|---|
| `tasks` | task_id, title, text (redacted), scenario, validation, is_demo |
| `runs` | run_id, task_id, parent_run_id, status, mode, config_snapshot (limits/settings/profile at start), state, counters, termination, result, review_flags, acceptance, drift, audit, compute_ms |
| `events` | see contract above; `UNIQUE(run_id, sequence)` |
| `approvals` | approval_id, run_id, call_id, tool_name, risk, original_args, final_args, requesting_agent, status, decided_by, decided_at, reason, execution_status, execution_result, request_event_id, expires_at |
| `tool_executions` | execution_id, run_id, call_id, **approval_id UNIQUE**, tool_name, risk, args, status, result, error, sanctioned, duration_ms |
| `outbox` | simulated external side effects (publish/send/delete/setting) |
| `drafts` | reversible local drafts |
| `settings`, `config_changes` | current settings + who changed what |
| `notifications` | operator notifications produced by an event-bus subscriber |
| `recovery_records` | failure type, precondition, config version, expected, observed, evidence, recovery action/run/time, residual limitation |
| `evaluations` | harness summaries + path to raw results |

## 6. Key design decisions (ADR summary)

| Decision | Alternatives | Rationale | Consequence |
|---|---|---|---|
| Single-process event-driven runtime with persisted events | Kafka / Redis / microservices | Demonstrable tomorrow on one laptop; the event contract is the same either way | No horizontal scaling (future work) |
| Deterministic simulated provider | Real LLM API | Offline, free, reproducible; makes the safety logic exactly testable | Results describe control-plane behaviour, not language quality |
| Termination checked *before* each turn and tool call | Ask the LLM to stop | Agents cannot bypass the controller | Some limits fire one step "early" by design (documented semantics) |
| Approval resumes the run through an event | Polling | True event-driven coupling; replay-safe | Duplicate events must be idempotent (claim-once guard) |
| Claim-once `UPDATE … WHERE execution_status IS NULL` + `UNIQUE(approval_id)` | In-memory flag | Survives restarts and replays | — |
| Settings snapshot per run | Live settings | Mid-run edits cannot weaken an active run | New settings apply to new runs only |
| Risk overrides may only *raise* risk | Free editing | No UI path can downgrade a consequential tool | — |
| Vanilla JS dashboard served by FastAPI | React + Vite | No build step or Node dependency for the demo | Less component reuse; React migration is future work |
| SimulatedClock in tests/evaluation | Real sleeps | Deterministic time-limit tests | Real-time behaviour verified separately in the live demo |

## 7. Security model (local demo)

* Allowlisted tools only; arguments validated by strict schemas; no shell, filesystem or network tool exposed to agents (`execute_shell` exists only as a PROHIBITED, unimplemented entry).
* Consequential tools must go through the gateway. If approval creation fails, the action is blocked (fail closed). Pending approvals never execute. Expired approvals block. Replays cannot execute twice.
* Secrets are redacted (keys like `password`/`token`/`api_key`, and patterns like `sk-…`, `Bearer …`) before anything is stored or logged.
* CORS is restricted to localhost origins. The API binds to 127.0.0.1.
* Accounts and roles: PBKDF2-hashed passwords, HttpOnly session cookies (8 h), sign-in throttling, roles client / expert / admin, optional Sign in with Google (OAuth + PKCE). Approval decisions are recorded under the signed-in user. Not yet: email verification, password reset, MFA, approver ≠ requester. See `limitations.md`.
