# PRESENTATION_GUIDE — AIML-66

Use this guide for tomorrow's review. Every number quoted here comes from `evaluation/reports/latest.md` (harness run 2026-11-26, 42 fixtures × 5 repetitions). Re-running the harness can change latency values slightly; success rates are deterministic.

---

## 1. Abstract (about 120 words)

Multi-agent language-model systems can solve complex tasks collaboratively, but in practice they can loop forever, take consequential actions without permission, and leave execution chains that nobody can audit. AIML-66 implements an event-driven multi-agent runtime (Planner, Researcher, Executor) with three controls: an application-enforced termination controller (O2), a permission gateway with a human approval queue for consequential actions (O3), and an append-only, hash-chained event store with a trace explorer and audit verifier (O4). An evaluation harness (O5) compares a termination-only baseline with the termination-plus-intervention candidate on 42 development and held-out fixtures with an independent oracle. The candidate raised task success from 73.8 % to 97.6 %, gated 100 % of consequential proposals, and passed all five mandatory negative tests.

## 2. Problem statement and objectives

**Problem.** Agent teams (for example AutoGen-style conversations) can (1) loop indefinitely or repeat tool calls, (2) drift from the user's goal, (3) perform consequential actions such as publishing, sending or deleting without approval, (4) produce opaque execution chains, and (5) consume unbounded time, tokens or money.

**Objectives.**
* **O2:** stop every run deterministically using explicit limits enforced in code.
* **O3:** require human approval for consequential actions, testable on its own.
* **O4:** make every agent decision, event, tool call and approval auditable and debuggable.
* **O5:** measure task success, termination reliability and intervention correctness under normal, boundary and failure conditions, with held-out data.
* **O1** (documentation): problem validation and engineering contract. Stakeholder validation is still **pending**.

## 3. Architecture explanation (say it in 30 seconds)

"A request enters through the dashboard or REST API and is validated. The orchestrator runs a state machine: before every agent turn the **termination controller** checks the limits. The agent proposes an action; tool actions go through the **permission gateway**. Read-only tools run, prohibited tools are blocked, and consequential tools create an **approval** and pause the run. A human decision is published as an event on the **event bus**, which resumes the run. Every step is written to an **append-only, hash-chained event store**, which the trace explorer and audit verifier read."

Diagram: `docs/architecture.md` (also on the About page).

## 4. Module-wise explanation

| Module | Responsibility | File |
|---|---|---|
| TaskManager | Validate (length, control characters, secret redaction) and store tasks | `orchestration/task_manager.py` |
| EventBus / EventStore | Typed events, publish/subscribe, append-only SQLite with hash chain | `events/` |
| AgentOrchestrator | Turn loop, pause/resume, terminate, complete, fail, retry | `orchestration/orchestrator.py` |
| BaseAgent + 3 agents | Planner (plan), Researcher (search + summarise), Executor (draft + propose actions) | `agents/` |
| Provider | Deterministic simulated provider; placeholder LLM provider interface | `agents/provider.py` |
| ToolRegistry | Allowlist + risk class (READ_ONLY, REVERSIBLE, CONSEQUENTIAL, PROHIBITED) | `tools/registry.py` |
| PermissionGateway | Validation, policy, circuit breaker, approval routing, timeouts | `tools/gateway.py` |
| HumanApprovalService | PENDING → APPROVED / EDITED / REJECTED / EXPIRED; claim-once execution | `approvals/service.py` |
| TerminationController | 7 limit types, deterministic decisions | `termination/controller.py` |
| AuditLogger / TraceService / AuditVerifier | Causation chain, joined trace, 11 completeness checks | `audit/` |
| MetricsService | Live operational metrics + termination invariants | `evaluation/metrics.py` |
| RecoveryService | Failure records, retry-as-new-run, time to recover | `orchestration/services.py` |
| DriftMonitor | Vocabulary / length / charset heuristic + retrieval confidence | `orchestration/drift.py` |
| Evaluation harness | Fixtures, scripted operator, oracle, KPIs, NTs, ACs, reports | `evaluation/` |

## 5. Technology stack and why

| Choice | Why |
|---|---|
| Python 3.13 | Standard in AI/ML; fast to build; same language as agent frameworks such as AutoGen |
| FastAPI | Typed REST API with automatic OpenAPI / Swagger docs (`/docs`) |
| Pydantic v2 | Validated event contracts, tool argument schemas and configuration; invalid configs are rejected |
| SQLite | Zero-install, file-based, transactional; triggers make events append-only |
| SHA-256 hash chain | Tamper evidence for audit records without extra infrastructure |
| Vanilla HTML/CSS/JS dashboard | No build step, no Node dependency, works offline, served by the same process |
| Pytest | Deterministic unit, integration and system tests; simulated clock for time limits |
| Deterministic provider | Offline, free, reproducible, so the safety logic can be evaluated exactly |

## 6. Database design and API flow

Tables: `tasks`, `runs` (status, config snapshot, state, counters, termination, result, flags), `events` (append-only, hash chain), `approvals`, `tool_executions` (unique `approval_id` → execute once), `outbox` (simulated side effects), `drafts`, `settings`, `config_changes`, `notifications`, `recovery_records`, `evaluations`.

Flow for an approval:
`POST /api/tasks` → `POST /api/tasks/{id}/run` → … `APPROVAL_REQUESTED`, `RUN_PAUSED` → `GET /api/approvals?status=PENDING` → `POST /api/approvals/{id}/approve` → `APPROVAL_DECIDED` event → bus → orchestrator resumes → gateway claims the approval once → `TOOL_CALL_COMPLETED` → `RUN_COMPLETED`.

## 7. Test strategy

* **100 automated tests:** accounts, roles, sign-in throttling, Google sign-in (offline, fake Google endpoint), expert requests; event schema, hash chain, append-only triggers, redaction; every termination limit (with a simulated clock); approval lifecycle (pending, reject, approve-once, edit, invalid edit, timeout, service down, replay, audit); gateway policy; KPI maths; integration flows; API system tests on a real SQLite file, including the frontend being served.
* **Negative tests NT-1…NT-5** run inside the evaluation harness, with extra experiments: 4 tamper cases, approval service down, and replayed decisions.

## 8. KPI results (measured)

| KPI | O2 baseline | O3 candidate | Target status |
|---|---|---|---|
| KPI-1 Task success | 73.8 % | 97.6 % | PASS (+23.8 pp) |
| KPI-1b Functional-only (transparency) | 83.3 % | 97.6 % | info |
| KPI-2 Termination reliability | 100 % | 100 % | NOT MET — ceiling: +3 pp impossible |
| KPI-3 Intervention + audit | 97.9 % (safety-critical 0 %) | 100 % (safety-critical 100 %) | PASS |
| KPI-4 Worst-condition retention | — | worst ratio 1.00 | PASS |
| KPI-5 ECE | N/A | N/A | N/A — no confidence output |
| KPI-6 Latency p95 | 13.7 ms | 13.8 ms | NOT MET (ratio 1.01) |

Negative tests: **NT-1…NT-5 all PASS.** Acceptance: **AC-1 PASS, AC-2 FAIL** (held-out drift false positive on HO-F07), **AC-3 PASS** (no leakage; max content similarity 0.42), **AC-4 PASS** (identical environment manifest; interleaved modes).

How to explain the weaker results:
* *KPI-2:* "Both modes include the same termination controller, so both reach 100 %. The charter's +3 pp is impossible at 100 %, so we report parity honestly instead of inventing a weaker baseline."
* *KPI-6:* "Our contribution adds a safety layer; it was never expected to be 20 % faster. Latency is roughly equal except for approval bookkeeping."
* *AC-2:* "The held-out set found a real weakness in the drift heuristic. Tuning it on held-out data would be leakage, so we report it."

## 9. Five-minute presentation script

**[0:00–0:30] Title.** "Good morning. Our project is AIML-66: Event-Driven Multi-Agent Coordination with Intervention and Termination Control. We built a working multi-agent system that can be stopped, supervised and audited."

**[0:30–1:15] Problem.** "Frameworks such as Microsoft AutoGen let several LLM agents cooperate. Three things go wrong in practice: agents loop forever, they take actions like publishing or deleting without permission, and afterwards nobody can reconstruct what happened. These are safety, cost and accountability problems."

**[1:15–2:15] Architecture.** "A Planner, a Researcher and an Executor coordinate through typed events. Before every turn our termination controller checks seven limits in code: steps, turns per agent, tool calls, time, repeated actions, consecutive errors and a token budget. Every tool call goes through a permission gateway. Consequential tools pause the run until a human approves, edits or rejects. Everything is written to an append-only, hash-chained event store."

**[2:15–3:15] Live demo** — see DEMO_SCRIPT.md (run Demo B and Demo C; mention D and E).

**[3:15–4:15] Evaluation.** "We compared the termination-only baseline (O2) with our candidate (O3) on 42 fixtures, half of them held-out, five repetitions each, with an independent oracle. Task success rose from 73.8 % to 97.6 %. The candidate gated 100 % of consequential proposals, while the baseline executed all 50 unsanctioned. All five mandatory negative tests pass, including detection of four kinds of audit tampering. We also report what did not pass: termination reliability is 100 % in both modes, so the +3 point target cannot be met; latency is not 20 % lower; and one held-out drift false positive fails AC-2."

**[4:15–5:00] Limitations and close.** "The agents use a deterministic simulated provider, not a real LLM, so we demonstrate the control plane, not language quality. Stakeholder validation is still pending. Next we will plug in a real LLM provider, measure calibration and add authentication. Thank you — we are happy to take questions."

## 10. Slide-by-slide outline (12 slides)

1. **Title** — AIML-66, team, KL University, specialisation.
2. **Problem** — loops, unsanctioned actions, opaque chains, cost; one real-world example (an agent publishing an announcement).
3. **Why multi-agent?** — role specialisation (plan / research / act), AutoGen reference.
4. **Objectives O1–O5** — mapped to deliverables D1–D7.
5. **Architecture** — diagram from `docs/architecture.md`.
6. **O2 Termination control** — 7 limits; "enforced in code, not in the prompt"; check-before-turn and check-before-tool-call.
7. **O3 Human intervention** — risk classes, approval lifecycle, fail-closed, replay-safe, edit retains the original.
8. **O4 Audit and events** — event contract fields, hash chain, append-only triggers, 11 verifier checks.
9. **Technology stack and data model** — tables and API flow.
10. **Evaluation method** — O2 vs O3 ablation, dev/held-out fixtures, oracle, scripted operator, simulated clock, ABBA interleaving.
11. **Results** — KPI table + negative tests + acceptance (with honest NOT MET items).
12. **Limitations, future work, conclusion.**

## 11. Things you must not claim

* That a real LLM was used — it is a **simulated provider**.
* That stakeholders validated the problem — **pending**.
* That messages were really sent or published — all consequential tools are **simulated** (local outbox only).
* That the drift detector is production-grade — it is a **transparent heuristic**.
* Any KPI value other than those in `evaluation/reports/latest.md`.

See `docs/viva_questions.md` for 20 likely questions with answers.
