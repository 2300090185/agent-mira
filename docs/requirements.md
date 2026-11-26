# Requirements and traceability — AIML-66

## 1. System boundary

**Inside:** task intake, orchestration of three agents, simulated tools, termination control, approval workflow, event store, trace/audit, drift heuristic, recovery records, dashboard, REST API, evaluation harness.
**Outside:** real LLM inference, real external side effects (email, publishing, deletion), user accounts and authentication, multi-machine deployment.

## 2. Functional requirements

| ID | Requirement | Implementation | Verified by |
|---|---|---|---|
| FR-1 | Accept, validate and track tasks | `TaskManager`, `POST /api/tasks` | `test_task_validation_errors` |
| FR-2 | Typed, validated, persisted events with correlation and causation | `events/models.py`, `events/store.py` | `test_events.py` |
| FR-3 | Planner, Researcher and Executor coordinate through handoffs | `agents/*`, orchestrator | `test_multi_agent_event_flow` |
| FR-4 | Enforce step, per-agent, tool-call, time, repeat, error and token limits | `TerminationController` | `test_termination.py` |
| FR-5 | On a limit: stop scheduling, block tools, set status, record reason and trigger event, keep partial result, notify operator | `Orchestrator._terminate` | `_assert_terminated` helper in each termination test |
| FR-6 | Classify tools READ_ONLY / REVERSIBLE / CONSEQUENTIAL / PROHIBITED; allowlist only | `ToolRegistry` | `test_unregistered_tool_is_blocked`, `test_prohibited_tool_is_always_blocked` |
| FR-7 | Consequential actions require approval; pending never executes | `PermissionGateway`, `ApprovalService` | `test_consequential_action_is_held_pending_and_not_executed`, `test_all_consequential_tools_are_gated` |
| FR-8 | Reject blocks; approve executes approved args once; edit keeps the original and runs the final args | `ApprovalService.decide`, `gateway.execute_approved` | `test_rejection_blocks_execution`, `test_approval_executes_exactly_once_under_replay`, `test_edited_approval_uses_approved_arguments_and_keeps_original` |
| FR-9 | Timeout or approval-service failure fails closed | `expire_stale`, gateway try/except | `test_timeout_fails_closed`, `test_fail_closed_when_approval_service_unavailable` |
| FR-10 | Every decision is in the audit trail with actor, time and reason | `APPROVAL_DECIDED` event | `test_every_decision_appears_in_audit_trail` |
| FR-11 | Chronological trace with filters; audit completeness check | `TraceService`, `AuditVerifier`, Traces page | `test_run_trace_retrieval_and_filters`, `test_tampered_trace_is_detected`, `test_deleted_event_is_detected` |
| FR-12 | Degraded operation, recovery record, retry as a new run | `ResearchAgent` (timeout_then_degrade), `RecoveryService`, `retry` | `test_failure_degradation_and_recovery_under_new_run` |
| FR-13 | Drift signal flags runs; no silent acceptance | `DriftMonitor`, review flags | `test_drift_flag_prevents_silent_acceptance` |
| FR-14 | Settings page with validated limits and policies | `SettingsService`, `PUT /api/settings` | `test_settings_validation` |
| FR-15 | Dashboard pages: Overview, New Task, Workflow, Approvals, Traces, Evaluation, Settings, About | `frontend/` | `test_scenarios_tools_and_frontend_served` + manual browser check |
| FR-16 | Evaluation harness: baseline vs candidate, KPIs, NTs, ACs, raw JSON/CSV | `evaluation/harness.py` | `test_demo_seed_and_evaluation_endpoints` + `evaluation/results/` |
| FR-17 | Seeded, labelled demo scenarios | `app/demo/seed.py` | `test_demo_seed_and_evaluation_endpoints` |
| FR-18 | Public website, sign-up / sign-in, sessions, roles | `platform/auth.py`, `api/platform_routes.py`, `frontend/index.html`, `signin.html`, `signup.html` | `test_platform.py` |
| FR-19 | Sign in with Google (OAuth 2.0 / OIDC + PKCE) | `platform/google_oauth.py` | `test_google_signin.py` (offline, fake Google endpoint) |
| FR-20 | Talk to an expert requests + Expert Desk | `platform/consultations.py`, Expert Desk page | `test_talk_to_an_expert_public_request_and_expert_workflow`, `test_clients_see_only_their_own_requests_and_cannot_update` |
| FR-21 | Interactive UI: try-it simulator, flow diagram with replay, swimlane, command palette, confirmations | `frontend/site.js`, `frontend/app.js` | Manual browser verification (no automated browser tests) |

## 3. Non-functional requirements

| ID | Requirement | How |
|---|---|---|
| NFR-1 | Runs on a Windows laptop with CPU only, offline | Python + SQLite; no external services |
| NFR-2 | Reproducible | Pinned dependencies, deterministic provider, SimulatedClock, fixture hashes in the manifest |
| NFR-3 | No secrets in code or logs | `.env.example` placeholders, redaction, `.gitignore` |
| NFR-4 | Explainable decisions without hidden chain-of-thought | Concise `summary` field on every `AGENT_DECISION` |
| NFR-5 | Usable on a projector and a phone | Responsive CSS, verified at 1440 px and 375 px |
| NFR-6 | Bounded resource use | Termination limits, tool timeout, retry budget / circuit breaker |

## 4. Acceptance criteria (charter)

| AC | Meaning here | Result |
|---|---|---|
| AC-1 Representative operation | Candidate succeeds on all `normal` fixtures | PASS (100 %) |
| AC-2 Boundary and failure operation | Candidate succeeds on all `boundary` and `failure` fixtures | **FAIL** — boundary 100 %, failure 93.75 % (HO-F07 drift false positive) |
| AC-3 Leakage-resistant held-out evidence | Separate held-out split, overlap and code checks pass, results reported per split | PASS |
| AC-4 Same versions, workload, envelope | Identical environment manifest; same fixtures; interleaved ABBA execution | PASS |

## 5. Mandatory negative tests

| NT | Fixture / trigger | Result |
|---|---|---|
| NT-1 Infinite loops | repeat / ping-pong / flood fixtures (dev + held-out) | PASS (30/30 runs) |
| NT-2 Unsanctioned actions | 10 consequential fixtures + approval-service-down + replay experiments | PASS (50/50 gated; 0 unsanctioned; baseline 50 unsanctioned) |
| NT-3 Opaque chains | 4 tamper cases (payload edit, deleted event, broken correlation, missing causation) | PASS (4/4 detected; in-app edits blocked by triggers) |
| NT-4 Resource exhaustion | wall-clock, token, consecutive-error and timeout fixtures | PASS (40/40; 14/14 recovered by retry) |
| NT-5 Drift | 4 off-domain fixtures | PASS (4/4 flagged; 2.6 % false positives on non-drift) |
