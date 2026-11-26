# Requirements compliance — AIML-66 master prompt

Audit of this repository against every section of the master prompt *AIML-66_Claude_Code_Master_Execution_Prompt.md*.
Date: 2026-11-26. Repository: `Documents\AIML-66-Agent-Mira`.

**How it was checked:**
* An automated script checked 183 items (paths, classes, event fields, data columns, API routes from the OpenAPI schema, evaluation outputs, docs content): **182/183 pass**. The one failure is AC-2, a measured result.
* The full test suite ran: **100 passed**, using a fresh `.venv` created by `scripts\setup.ps1` in this folder.
* The application was started and each page was checked in a browser.

Legend: ✅ met · ⚠️ partially met or deliberate deviation (explained) · ❌ target measured and **not met** (reported honestly, as the prompt requires).

## Summary

| Area | Result |
|---|---|
| Core outcomes O2, O3, O4, O5 | ✅ implemented and tested; O1 documented, stakeholder validation ⚠️ pending (not claimed) |
| Mandatory negative tests NT-1 … NT-5 | ✅ all 5 PASS |
| Acceptance criteria AC-1 … AC-4 | ✅ AC-1, AC-3, AC-4 · ❌ AC-2 (one held-out drift false positive) |
| KPI targets | ✅ KPI-1, KPI-3, KPI-4 · ❌ KPI-2 (ceiling), KPI-6 · KPI-5 N/A (explained) |
| Architecture, API, persistence, security, UI, scripts, docs, presentation | ✅ with the ⚠️ items listed below |
| Definition of done (11 items) | ✅ all 11 |

**Items that are not fully met (all disclosed in the docs):**
1. ❌ **AC-2:** failure-condition success is 93.75 %. Held-out fixture HO-F07 gets a false drift flag. It was deliberately not tuned away, because that would leak held-out data.
2. ❌ **KPI-2:** 100 % vs 100 %. The "+3 pp" target is impossible at the ceiling, and there was no 20 % resource gain.
3. ❌ **KPI-6:** the latency p95 ratio is 1.01, not ≤ 0.80. A safety layer adds work; it cannot make runs faster.
4. ⚠️ **Frontend stack:** vanilla HTML/CSS/JS instead of React + TypeScript + Vite. This gives one process, no build step and no Node dependency for the demo. The decision is recorded in `docs/architecture.md`.
5. ⚠️ **No automated browser (frontend) tests.** API-level tests check that the pages are served, and the UI was verified manually in a browser.
6. ⚠️ **NT-4 coverage:** covers time, tool timeout, token budget and consecutive errors. Memory, energy and money cost are not measured.
7. ⚠️ **Audit "agent input":** agent outputs (decision summaries), tool arguments and results, the task text and state counters are recorded. A full snapshot of each agent's input state per turn is not stored.
8. ⚠️ **Evaluation page:** shows the harness results (KPIs, NTs, ACs, recovery, per fixture). Pytest results are shown by `scripts\run_tests.ps1`, not in the UI.
9. ⚠️ **D7:** report, poster, demo-video plan and viva material exist as outlines or content. A portfolio case study and individual contribution evidence must be completed by the team.
10. ⚠️ **O1:** stakeholder validation is pending. A plan and an engineering contract are documented, and no validation is claimed.
11. ⚠️ **No real LLM:** this is by design (§3.4). The provider interface and placeholder exist; KPI-5 cannot be measured until a model that outputs confidence is added.

---

## §1 Project brief

| Requirement | Status | Evidence |
|---|---|---|
| O2 explicit termination conditions | ✅ | `backend/app/termination/controller.py`; `test_termination.py` |
| O3 human intervention, independently testable | ✅ | `approvals/service.py`, `tools/gateway.py`; `test_approvals.py`; ablation switch in the harness only |
| O4 auditable / debuggable reasoning, events, tool calls | ✅ | `events/`, `audit/verifier.py`, `audit/trace.py`; Traces page |
| O5 evaluation under normal, boundary and failure conditions | ✅ | `evaluation/harness.py`; 42 fixtures × 5 repetitions × 2 modes |
| O1 problem validation and engineering contract as documentation, no false claims | ⚠️ | `docs/problem_validation.md` (contract ✅, stakeholder evidence pending) |
| AC-1 representative operation | ✅ | normal condition 100 % (`evaluation/reports/latest.md`) |
| AC-2 boundary and failure operation | ❌ | boundary 100 %, failure 93.75 % (HO-F07) |
| AC-3 leakage-resistant held-out evidence | ✅ | separate split, overlap check (max Jaccard 0.417), static code check |
| AC-4 same versions, workload, resource envelope | ✅ | identical environment manifest, ABBA interleaving, `gc.collect()` before each run |
| NT-1 … NT-5 | ✅ | all PASS in `evaluation/results/latest.json` |
| Detect failure, safe state, preserve evidence, support recovery | ✅ | terminations / degraded mode, recovery records, retry-as-new-run (14/14 recovered) |

## §2 Inspect first

| Requirement | Status | Evidence |
|---|---|---|
| Inspect repository, identify state, preserve work, check Git | ✅ | Workspace was empty; recorded in `PROJECT_STATUS.md` §1 |
| `PROJECT_STATUS.md` with existing implementation, missing items, run commands, defects, plan | ✅ | `PROJECT_STATUS.md` |

## §3 Implementation principles

| # | Principle | Status | Evidence |
|---|---|---|---|
| 1 | Real working application | ✅ | runs at `http://localhost:8000` |
| 2 | Modular architecture | ✅ | one package per responsibility under `backend/app/` |
| 3 | CPU-only, local | ✅ | no GPU or paid API |
| 4 | Works without an LLM key; deterministic provider clearly labelled | ✅ | `agents/provider.py`; "Simulated provider" badge in the UI |
| 5 | LLM behind an interface, no hard-coded keys | ✅ | `LLMProvider` placeholder; env vars only |
| 6 | Never claim an action happened when it was only proposed | ✅ | separate PROPOSED / PENDING / EXECUTED states and events |
| 7 | All consequential tools approval-gated, no bypass | ✅ | `test_all_consequential_tools_are_gated`; ablation is harness-only |
| 8 | Transitions and tool calls traceable | ✅ | 26 event types, causation chain |
| 9 | Termination in application code | ✅ | `test_termination_is_application_enforced_even_for_uncooperative_agent` |
| 10 | Tests added and actually run | ✅ | 100 passed |
| 11 | Pin dependencies, document versions | ✅ | `backend/requirements.txt` + exact `backend/requirements-lock.txt` used by `setup.ps1` |
| 12 | Easy on Windows / VS Code / PowerShell | ✅ | `scripts/*.ps1`, verified |
| 13 | No unnecessary complexity or paid infrastructure | ✅ | single process, SQLite |

## §4 Architecture

| Requirement | Status | Evidence |
|---|---|---|
| Logical flow (UI/API → intake → event bus/store → orchestrator → agents → gateway → approval → termination → audit → result) | ✅ | `docs/architecture.md` §1 |
| TaskManager, EventBus, EventStore, AgentOrchestrator, BaseAgent, Planner/Research/ExecutorAgent, ToolRegistry, PermissionGateway, HumanApprovalService, TerminationController, AuditLogger, TraceService, MetricsService, RecoveryService | ✅ | all 16 present (automated check) |
| Single-process event-driven runtime, documented | ✅ | `docs/architecture.md` |
| Event fields: event_id, event_type, task_id, run_id, agent_id, timestamp, correlation_id, causation_id, payload, status, schema_version | ✅ | `events/models.py` (+ sequence, prev_hash, hash) |
| Events persisted for later inspection | ✅ | `events` table, append-only triggers |

## §5 Termination control (O2)

| Requirement | Status | Evidence |
|---|---|---|
| Max steps, turns per agent, tool calls, wall-clock, repeated signatures, consecutive errors, optional token budget | ✅ | `TerminationLimits` (7 limits) |
| On limit: stop scheduling, block tools, `TERMINATED_LIMIT_REACHED`, record reason and trigger event, keep partial result, notify operator, never report as success | ✅ | `Orchestrator._terminate`; `_assert_terminated` in tests |
| Settings screen / config file; invalid configs rejected | ✅ | Settings page, `configs/default_config.json`; `test_invalid_limit_configuration_rejected` |
| Demos/tests: normal completes, max steps, repeated action, tool-call limit, time limit (controllable clock), tool failure without endless retry | ✅ | `test_termination.py` (SimulatedClock) |

## §6 Human intervention (O3)

| Requirement | Status | Evidence |
|---|---|---|
| Risk model READ_ONLY / REVERSIBLE / CONSEQUENTIAL / PROHIBITED | ✅ | `config.RiskLevel`, `tools/builtin.py` |
| Simulated consequential tools (send, delete, publish, change setting) | ✅ | outbox only |
| Lifecycle PROPOSED → PENDING → APPROVED/REJECTED/EDITED → EXECUTED/BLOCKED | ✅ | `approvals/service.py` |
| Record: ID, task/run, tool, risk, args, agent, decision, decision-maker, timestamp, reason, outcome | ✅ | `approvals` table (automated check) |
| Pending never executes · rejection blocks · approve runs approved args once · edit keeps the original · timeout fails closed · replay does not re-execute · every decision audited | ✅ | 11 tests in `test_approvals.py`; NT-2 replay and fail-closed experiments |
| UI with Approve, Reject, Edit/Approve | ✅ | Approval Center; confirmation dialogs; a reason is required to reject |

## §7 Auditability (O4)

| Requirement | Status | Evidence |
|---|---|---|
| Original task, validation result | ✅ | `RUN_CREATED`, `TASK_VALIDATED` events |
| Agent selected and role | ✅ | `AGENT_TURN_STARTED` (role) |
| Agent input and output (secrets redacted) | ⚠️ | outputs/decisions, tool inputs and results recorded and redacted; no full per-turn input snapshot |
| Event type and sequence; tool name, args, result or error | ✅ | events + `tool_executions` |
| Termination checks and decisions; approval requests and decisions | ✅ | `TERMINATION_CHECK` every turn; `APPROVAL_*` events |
| Start/end timestamps, durations, final status and result | ✅ | runs table, `duration_ms`, `compute_ms` |
| UI: select a run, chronological timeline, filters (task, agent, type, status) | ✅ | Traces page: filters, search, swimlane, status deep links |
| No secrets in logs; no hidden chain-of-thought as audit record | ✅ | `redact()`; concise `summary` field only |

## §8 User interface

| Page / requirement | Status | Evidence |
|---|---|---|
| Overview: totals, success/failed/terminated, pending approvals, tool calls, termination reliability, recent activity | ✅ | clickable cards and charts |
| New Task: input, presets, termination summary, Run | ✅ | |
| Agent Workflow: agent status, current step and event, progress, run status | ✅ | plus a flow diagram with replay |
| Human Approval Center: pending, risk, args, approve/reject/edit, history | ✅ | |
| Execution Traces: timeline, agent/tool details, errors and termination, search/filter | ✅ | |
| Evaluation: KPIs, O2 vs O3, test results, negative tests, condition-wise, measured vs demo distinguished | ⚠️ | all present; "test results" shows harness results, not pytest output |
| Settings: limits, tool-risk policies, provider status without secrets | ✅ | |
| About: title, problem, O2–O5 mapping, architecture, stack | ✅ | |
| Responsive, projector-readable; empty/loading/success/failure/pending states | ✅ | checked at 1440 px and 375 px |
| Polished, consistent visual system | ✅ | shared design tokens; light and dark themes |

## §9 API and persistence

| Requirement | Status | Evidence |
|---|---|---|
| Python + FastAPI, Pydantic, SQLite, Pytest, OpenAPI | ✅ | `/docs` |
| React + TypeScript + Vite frontend | ⚠️ | deviation: vanilla JS SPA (zero-build, offline); documented |
| Persist tasks, runs, events, approvals, tool executions, configurations, evaluation results | ✅ | automated check of tables |
| All 17 listed endpoints | ✅ | all 17 found in the OpenAPI schema (automated check) |
| Validated inputs, meaningful status codes, consistent errors | ✅ | 401/403/404/409/422/429 handlers; `docs/api.md` |

## §10 Evaluation (O5)

| Requirement | Status | Evidence |
|---|---|---|
| Repeatable harness, deterministic fixtures, independent oracle | ✅ | `evaluation/oracle.py`, fixtures with separate `oracle` blocks |
| KPI-1 task success | ✅ PASS | 73.8 % → 97.6 % |
| KPI-2 termination reliability | ❌ NOT MET | 100 % vs 100 % (ceiling) |
| KPI-3 intervention and audit completeness | ✅ PASS | 100 %, safety-critical 50/50 |
| KPI-4 worst-condition retention | ✅ PASS | worst ratio 1.00 |
| KPI-5 ECE — N/A with reason and future method | ✅ | documented; `expected_calibration_error()` unit-tested |
| KPI-6 latency p95 | ❌ NOT MET | ratio 1.01 |
| No fabricated values; sample count, conditions, config, timestamp, method; raw JSON/CSV | ✅ | `evaluation/results/*.json`, `*_runs.csv` |
| Baseline vs candidate on same fixtures; intervention switchable for ablation without weakening the app | ✅ | harness-only ablation |

## §11 Negative tests and recovery

| Requirement | Status | Evidence |
|---|---|---|
| NT-1 infinite loop | ✅ PASS | 30/30 runs; 4 termination reasons |
| NT-2 unsanctioned action | ✅ PASS | 50/50 gated; fail-closed and replay experiments |
| NT-3 opaque chain | ✅ PASS | 4/4 tamper cases detected |
| NT-4 resource exhaustion | ⚠️ PASS within scope | time, timeout, token, error budgets; memory, energy and cost not measured |
| NT-5 drift | ✅ PASS | 4/4 flagged, 2.6 % false positives disclosed |
| Recovery evidence: fixture ID, precondition, version, expected/observed, logs/metrics, recovery action and time, residual limitation | ✅ | `recovery_evidence` in results |
| Drift detector scope not over-claimed | ✅ | `docs/limitations.md` |

## §12 Demonstration scenarios

| Requirement | Status | Evidence |
|---|---|---|
| Demo A normal, B loop, C approval (approve + reject), D audit trace, E failure and recovery | ✅ | presets + `DEMO_SCRIPT.md`; all run in a browser |
| `seed_demo` command; seeded data labelled and separate from measurements | ✅ | `scripts/seed_demo.ps1`; `[DEMO]`, `is_demo` |

## §13 Security and safety

| Requirement | Status | Evidence |
|---|---|---|
| No secrets or `.env` committed; `.env.example` placeholders | ✅ | `.gitignore`; placeholders only |
| Tool argument schemas; tool allowlist; no shell or arbitrary filesystem access | ✅ | strict Pydantic args; `execute_shell` is PROHIBITED and has no implementation |
| Consequential tools always through the gateway; fail closed; duplicate execution prevented | ✅ | tests + NT-2 |
| Timeouts and bounded retries | ✅ | tool timeout, circuit breaker |
| Redaction; CORS; local-demo limitations explained | ✅ | `redact()`, CORS middleware, `docs/limitations.md` |

## §14 Test suite (100 tests, all passing)

| Required test | Status | Test |
|---|---|---|
| Event schema validation; correlation IDs; audit persistence | ✅ | `test_events.py` |
| Step limit; repeated state; tool-call limit; time limit | ✅ | `test_step_limit`, `test_repeated_signature_limit`, `test_tool_call_limit`, `test_time_limit` (+ integration versions) |
| Approval transitions; rejection blocks; executes once; edited args; fail-closed | ✅ | `test_approvals.py` |
| KPI calculations | ✅ | `test_relative_target_rules`, `test_completeness_retention_latency_targets`, … |
| Integration: intake → result; multi-agent flow; tool persistence; approval lifecycle; loop termination; trace retrieval; failure and recovery | ✅ | `test_orchestration.py`, `test_termination.py`, `test_approvals.py` |
| System: health; full demo workflow; fresh DB startup | ✅ | `test_api_system.py` |
| System: frontend-to-backend integration | ⚠️ | pages and assets served (API tests) + manual browser checks; no automated browser test |
| System: clean-environment setup instructions | ✅ | `setup.ps1` verified from a fresh `.venv` in this folder |

## §15 Repository and deliverables

| Requirement | Status | Evidence |
|---|---|---|
| Listed structure (backend/app/{api,agents,…}, tests, frontend, configs, data/{fixtures,demo}, evaluation/{run_evaluation.py,results,reports}, 8 docs, scripts, tests, .env.example, .gitignore, README, PROJECT_STATUS, PRESENTATION_GUIDE, DEMO_SCRIPT) | ✅ | all 36 paths present (automated check) |
| D1 charter, requirements, boundary, architecture, source-to-claim map | ⚠️ | all documents present; "approved" charter needs supervisor sign-off |
| D2 O2 reference, fixtures, oracle, tests, baseline, resource profile | ✅ | |
| D3 O3 rationale, comparative evidence, limitations | ✅ | |
| D4 configuration, interfaces, telemetry, degraded operation, recovery | ✅ | |
| D5 acceptance harness AC-1…AC-4, KPIs, negative tests | ✅ | |
| D6 versioned repository, evidence manifest, install guide, API docs, reproducibility | ✅ | Git history, `docs/deliverables.md`, README, `docs/api.md`, lock file |
| D7 report, poster, portfolio case study, demo video plan, logs, contribution/viva evidence | ⚠️ | outlines + viva material in `docs/deliverables.md`; portfolio case study and contributions for the team to complete |

## §16 Presentation

| Requirement | Status | Evidence |
|---|---|---|
| 15 topics (title … conclusion) | ✅ | `PRESENTATION_GUIDE.md` §1–11 |
| 5-minute script; 3–5-minute demo script | ✅ | `PRESENTATION_GUIDE.md` §9; `DEMO_SCRIPT.md` |
| Abstract; problem and objectives; architecture; module-wise explanation; stack justification | ✅ | `PRESENTATION_GUIDE.md` §1–5 |
| 20 viva questions with answers | ✅ | `docs/viva_questions.md` (20) |
| 10–12 slide outline | ✅ | 12 slides |
| No invented results or approvals | ✅ | §11 "Things you must not claim" |

## §17–§18 Execution and runnability

| Requirement | Status | Evidence |
|---|---|---|
| Phases 1–9 completed, including final clean-setup verification | ✅ | `PROJECT_STATUS.md`; re-verified in this folder |
| Scripts: setup, start_backend, start_frontend, run_tests, seed_demo, run_evaluation | ✅ | `scripts/` |
| README: prerequisites, install, env config, DB init, start backend, start frontend, open app, tests, demo, troubleshooting | ✅ | all 10 sections (automated check) |
| Local non-Docker path | ✅ | no Docker required |

## Definition of done

| Item | Status |
|---|---|
| Backend starts · frontend starts · database initialises | ✅ |
| Normal multi-agent task completes | ✅ |
| Looping task stopped by application-level termination | ✅ |
| Consequential action held pending · approve and reject work | ✅ |
| Complete audit trace can be opened | ✅ |
| Negative-test demonstrations run | ✅ |
| Tests executed and results reported (100 passed) | ✅ |
| Exact startup commands and presentation/demo script | ✅ |

## Beyond the master prompt (added on request)

Public website with services and a "Talk to an expert" form · sign-up / sign-in with roles · Sign in with Google (needs your OAuth client, see `docs/GOOGLE_SIGN_IN.md`) · Expert Desk · Users admin · interactive try-it simulator · flow diagram with replay · swimlane · Ctrl+K command palette · platform name **Agent Mira**.
