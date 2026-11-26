# O1 — Problem validation and engineering contract

## 1. Status of validation

| Evidence type | Status |
|---|---|
| Literature / framework review (AutoGen and multi-agent safety practice) | Background summarised below |
| Stakeholder interviews or survey | **PENDING — no stakeholder evidence has been collected or supplied. None is claimed.** |
| User study | **Not performed** |
| Deployment / production use | **None** |

## 2. Problem hypothesis

Teams adopting LLM multi-agent frameworks need (a) a guarantee that runs stop, (b) a human checkpoint before irreversible actions, and (c) an audit trail good enough to debug and to account for what an agent did. Without these, organisations cannot safely let agents act on their behalf.

## 3. How to validate (planned for Capstone II)

1. Interview 5–8 potential users (lab coordinators, department IT staff, students building chatbots). Questions: frequency of runaway agents, which actions need sign-off, what an auditor needs to see.
2. A short survey (Likert) on the value of each control and an acceptable approval latency.
3. A usability walk-through of the Approval Center with 3–5 participants (time to decision, errors).
4. Record the evidence in this file (date, participant role, anonymised notes), and update requirements if needed.

## 4. Engineering contract

| Clause | Contract | Enforced by |
|---|---|---|
| C1 Termination | Every run ends in a final status within the configured limits; no tool call after termination | `TerminationController`, gateway `RUN_TERMINATED` block, invariant metric |
| C2 Sanction | No consequential tool executes without an APPROVED/EDITED decision; pending/rejected/expired never execute; at most one execution per approval | Gateway + `ApprovalService.claim_execution` + `UNIQUE(approval_id)` |
| C3 Prohibition | PROHIBITED tools never execute and are never offered for approval | Gateway policy check |
| C4 Auditability | Every run's events form a contiguous, correlated, causally linked, hash-chained sequence; every tool request is resolved; every decision is recorded | `AuditVerifier` (11 checks) |
| C5 Honesty | Partial, blocked, degraded or drifting runs are never `ACCEPTED` | Review flags + acceptance rule |
| C6 Privacy | Secrets are redacted before storage | `redact()` in the event store and task intake |

## 5. Source-to-claim map

| Claim in the presentation | Source / evidence |
|---|---|
| "Agents are stopped by application code" | `backend/app/termination/controller.py`; `test_termination_is_application_enforced_even_for_uncooperative_agent` |
| "Pending actions never execute" | `test_consequential_action_is_held_pending_and_not_executed`; NT-2 in `evaluation/results/latest.json` |
| "A replayed approval executes once" | `test_approval_executes_exactly_once_under_replay`; `replay_experiment` |
| "Tampering is detected" | `test_tampered_trace_is_detected`, `test_deleted_event_is_detected`; NT-3 `tamper_experiment` |
| "Task success 73.8 % → 97.6 %" | `evaluation/reports/latest.md`, KPI-1 |
| "100 % of consequential proposals gated" | KPI-3 safety-critical 50/50 |
| "Termination reliability 100 % in both modes" | KPI-2 |
| "Latency not improved" | KPI-6 ratio 1.05 |
| "AutoGen-style multi-agent coordination" | Reference context only; this project does not use or modify AutoGen code |
| "Problem validated by stakeholders" | **Not claimed** (pending) |
