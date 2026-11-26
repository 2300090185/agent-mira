# Agent Mira: Event-Driven Multi-Agent Coordination with Termination and Intervention Control

Nov 26, 2026 · @krishna

**\[Author name(s)\], \[Guide name\]** — Department of Computer Science and Engineering (AI & ML), KL University. Capstone project AIML-66.

## Abstract

Multi-agent systems built on large language models (LLMs) can fail to terminate, execute consequential actions without human consent, and leave execution histories that cannot be reconstructed. Current frameworks largely delegate these concerns to prompt instructions or developer-set options. We present Agent Mira, an event-driven multi-agent runtime that enforces three controls in application code: a termination controller that evaluates seven resource and progress limits before every agent turn and tool call; a permission gateway that routes consequential tool calls to a fail-closed human approval queue; and an append-only, SHA-256 hash-chained event store validated by an 11-check audit verifier.

We evaluate the intervention subsystem in a paired ablation, termination only (O2) against termination plus human approval (O3), on 42 fixtures (21 development, 21 held out) scored by an oracle the system never reads. Task success increased from 73.8% (95% CI 58.9–84.7) to 97.6% (87.7–99.6; exact McNemar p = 0.002). Because task success counts unapproved actions as failures, we also report functional success, which ignores consent; it increased from 83.3% to 97.6% (p = 0.031). Every consequential proposal in the candidate (10 fixtures, 50 runs) was held for a human decision, against none in the baseline. Termination reliability was 100% in both modes, and the 95th-percentile latency ratio was 1.01 (bootstrap 95% CI 0.94–1.08). All five mandatory negative tests passed, including detection of four classes of log tampering and recovery of 14 of 14 failed runs.

Agents run on a deterministic, rule-based provider with injected misbehaviour, so the findings characterise the control plane rather than the behaviour of any LLM. One held-out drift false positive, and two charter targets that the ablation design cannot reach, are reported as unmet.

**Index terms:** multi-agent systems, large language models, human-in-the-loop, termination control, audit logging, AI safety, event-driven architecture.

## 1. Introduction

Teams of LLM agents now plan, research and act together, coordinated by frameworks such as AutoGen \[1\], CAMEL \[2\] and MetaGPT \[3\]. Giving agents tools turns their mistakes into actions. Studies of multi-agent failures report agents that repeat steps and miss termination conditions \[4\]. Older safety work stresses that a system must stay interruptible and must not cause unwanted side effects \[5\], \[6\].

Three risks follow for anyone deploying such a team. First, a run may never end, or may burn time and tokens long after it stopped making progress. Second, an agent may publish, send, delete or reconfigure something no person approved. Third, when something goes wrong, the chain of decisions and tool calls may be impossible to reconstruct or to trust.

Prompt instructions such as "stop when done" or "ask before publishing" are requests the model can ignore. This work moves each control out of the prompt and into the runtime that executes the agents, then measures whether that helps.

We ask four research questions:

1. **RQ1.** Can limits enforced in application code stop every run, including runs whose agents never choose to stop?
2. **RQ2.** Does adding a human approval step for consequential actions raise task success without lowering termination reliability or raising latency?
3. **RQ3.** Can every run's execution chain be made complete, correlated and tamper-evident?
4. **RQ4.** Do these properties hold under boundary, failure and drift conditions, on fixtures held out from development?

Our contributions are:

1. An event-driven multi-agent runtime (Planner, Researcher, Executor) whose every transition is a typed, persisted event.
2. A termination controller with seven limits, checked before every turn and every tool call, independent of agent cooperation.
3. A human-intervention subsystem with explicit approve, reject and edit decisions, fail-closed timeouts and replay-safe execution.
4. A hash-chained, append-only event store with an 11-check audit verifier.
5. An evaluation harness: a paired baseline/candidate ablation on development and held-out fixtures, an oracle hidden from the system, six KPIs, five mandatory negative tests, and exact tests at the fixture level.
6. A runnable implementation with 100 automated tests, released as the AIML-66 artefact.

## 2. Related work

**Multi-agent LLM frameworks.** AutoGen \[1\] composes conversable agents and lets developers bound a conversation, for example by a maximum number of turns or a termination message. CAMEL \[2\] studies role-playing agents that cooperate on a task. MetaGPT \[3\] encodes standard operating procedures into agent roles. ReAct \[7\] interleaves reasoning with tool actions, the pattern our Researcher and Executor follow. These frameworks make coordination easy. Termination and human input are usually options set by the developer rather than guarantees enforced and measured by the runtime.

**Failure modes.** Cemri et al. \[4\] catalogue failures of multi-agent LLM systems, including repeated steps and agents unaware of termination conditions. Our negative tests NT-1 and NT-4 inject exactly these behaviours.

**Interruptibility and oversight.** Amodei et al. \[5\] list concrete safety problems such as negative side effects and scalable oversight. Orseau and Armstrong \[6\] define agents that can be interrupted safely. We take a systems view of both: interruption and approval sit outside the agent, so an agent cannot reason its way around them. Amershi et al. \[8\] give guidelines for human-AI interaction, such as supporting efficient correction. Our edit-and-approve decision follows that guidance.

**Tamper-evident logging.** Schneier and Kelsey \[9\] proposed secure audit logs with chained hashes. Crosby and Wallach \[10\] studied efficient tamper-evident log structures. Event sourcing \[11\] stores state changes as an append-only sequence of events. We combine these ideas: every agent decision, tool call and approval is an event in a per-run hash chain.

**Drift and calibration.** Concept-drift detection is surveyed by Gama et al. \[12\]. Expected calibration error (ECE) is a standard calibration measure \[13\]. We use a deliberately simple input-drift heuristic and report ECE as not applicable to our deterministic provider.

**Guardrails and agent-safety evaluation.** Programmable guardrail layers such as NeMo Guardrails \[14\] constrain model inputs and outputs, but they act on text rather than on the tool calls an agent executes. ToolEmu \[15\] exposes risky tool use in an LM-emulated sandbox, and AgentDojo \[16\] measures robustness to prompt injection; both evaluate agents, not the runtime controls around them. Shavit et al. \[17\] recommend governance practices for agentic systems, among them human approval for high-stakes actions, interruptibility and legible activity logs. We implement three of these practices as runtime mechanisms and measure their effect.

**Gap.** We are not aware of an evaluation that measures runtime-enforced termination, human approval and audit completeness together, as a paired ablation on held-out fixtures with fail-closed, replay and tamper tests. This paper provides one at small scale and with a simulated provider. It is a systems evaluation, not a benchmark of agent capability.

## 3. System design

Agent Mira is a single-process, event-driven runtime written in Python with FastAPI, Pydantic and SQLite (Fig. 1). A task enters through a web dashboard or REST API, is validated and stored, and starts a run. The orchestrator then drives a resumable state machine. Before each agent turn it asks the termination controller whether the run may continue. Each tool call the agents propose goes through the permission gateway. Every step is appended to the event store and published on an in-process event bus, which other components subscribe to.

&#91;embedded content: Fig. 1. Agent Mira architecture · from the AIML-66 implementation\]

Read top to bottom: no tool call reaches execution without passing the controller and the gateway, and every step lands in the event store.

**Agents.** The Planner turns the task into bounded research queries and explicit actions. The Researcher searches a 26-document local knowledge base and extracts key points. The Executor drafts the deliverable and proposes actions such as publishing an announcement. Agents return a decision (tool call, hand-off or final answer) with a one-line summary, never hidden reasoning.

**Provider.** Agents run on a deterministic, rule-based provider. Controlled misbehaviour is injected through behaviour profiles: repeat the same search, keep issuing new searches, hand off back and forth, retry a failing tool, or call a slow service. A real LLM can sit behind the same provider interface. This makes every run reproducible but means the results describe the controls, not a model.

**Event contract.** Every state change is a typed, immutable event (Table 1).

| Field | Meaning |
| --- | --- |
| event\_id, event\_type | Unique id; one of 26 types, e.g. AGENT\_DECISION, TOOL\_CALL\_REQUESTED, APPROVAL\_DECIDED, TERMINATION\_TRIGGERED |
| task\_id, run\_id, agent\_id | Owning task and run; the planner, researcher, executor, a human or a system component |
| sequence, timestamp | Position 1..n within the run; ISO-8601 UTC time |
| correlation\_id, causation\_id | The run; the event that caused this one |
| status, payload | OK, PENDING, WARN, ERROR or BLOCKED; structured data with secrets redacted |
| prev\_hash, hash | SHA-256 chain over the canonical event (Section 6) |

*Table 1. Event contract (schema version 1.0).*

**Tool risk model.** Only registered tools can run, and each carries a risk level (Table 2). Arguments are validated against a strict schema. Risk can be raised in settings but never lowered.

| Risk level | Gateway behaviour | Tools in this build |
| --- | --- | --- |
| Read-only | Runs automatically | search\_knowledge\_base, summarize\_documents, external\_lookup, slow\_report\_generator |
| Reversible | Runs automatically and is logged | write\_draft |
| Consequential | Pauses the run for a human decision | publish\_announcement, send\_message, delete\_record, change\_system\_setting |
| Prohibited | Always blocked, never offered for approval | execute\_shell (no implementation exists) |

*Table 2. Tool risk levels. All consequential tools are simulated and only write to a local outbox table.*

## 4. Termination control (O2)

The termination controller stops a run from counters that agents cannot change, so a run ends whether or not its agents cooperate. It enforces seven limits (Table 3). Each limit is checked at the earliest point where it can be decided.

| Limit | Default | Checked |
| --- | --- | --- |
| Total agent steps | 40 | Before every turn |
| Turns per agent | 20 | Before every turn |
| Active wall-clock time | 60 s | Before every turn |
| Consecutive tool errors | 3 | Before every turn |
| Estimated token budget | 20,000 | Before every turn and after each decision |
| Identical action repeats | 3 | After each decision (action signature) |
| Tool calls | 25 | Before every tool call |

*Table 3. Termination limits. Defaults live in a validated configuration file; invalid values (for example a per-agent limit above the total) are rejected. Each run stores a snapshot, so edits never weaken a run in progress.*

Repeated-state detection fingerprints each decision. The signature is a hash of the agent, decision kind, tool, normalised arguments and hand-off payload. A run stops before turn t + 1 when any limit is reached:

```latex
\text{stop}_{t+1} \iff s_t \ge S \;\lor\; u_{a,t} \ge U \;\lor\; \tau_t \ge T \;\lor\; e_t \ge E \;\lor\; k_t \ge K \;\lor\; \max_\sigma c_t(\sigma) > R \;\lor\; n_t \ge N
```

Here s is steps, u is the next agent's turns, τ is active seconds, e is consecutive errors, k is estimated tokens, c(σ) counts each signature and n is tool calls. Time spent waiting for a human is excluded from τ; the approval timeout bounds that wait separately.

**On a limit.** The controller sets status TERMINATED\_LIMIT\_REACHED and records the reason, the limit, the observed value and the triggering event. The gateway refuses any further tool call for that run. The partial result is preserved, the operator is notified, a recovery record is written, and the run is marked as requiring review, never as a success.

**Bounded retries.** A failing tool may be retried once by default. After that its circuit opens and further calls count as errors. A well-behaved agent then falls back to local data and the run ends in a degraded but completed state. A naive agent that keeps retrying is stopped by the consecutive-error limit.

## 5. Human intervention (O3)

Every consequential tool call pauses its run until a named person decides, and no path executes it without that decision. When the gateway sees a consequential call, it creates an approval record and the orchestrator pauses the run. The record holds the approval and run ids, tool, risk level, proposed arguments, requesting agent and expiry time.

A reviewer then chooses one of three decisions:

- **Approve:** the action runs once, with the proposed arguments.
- **Reject:** the action is blocked and the run ends as BLOCKED, with the reason recorded.
- **Edit and approve:** the reviewer changes the arguments, which are re-validated against the tool schema. Only the edited arguments run; the original proposal is kept for the audit.

The decision is published as an event, and the orchestrator resumes the run from that event. The lifecycle is PROPOSED → PENDING → APPROVED, EDITED, REJECTED or EXPIRED, with a separate execution outcome of EXECUTED, FAILED or BLOCKED.

**Guarantees.** Six properties are enforced in code and each has an automated test:

1. A pending action never executes; resuming a run whose approval is still pending is refused.
2. A rejected action never executes.
3. An approved action runs with exactly the approved arguments.
4. An approval that expires before a decision is blocked (fail closed). A late approval is refused with HTTP 409.
5. If the approval service itself fails, the action is blocked rather than executed (fail closed).
6. An approval executes at most once, even if the decision or its event is replayed.

Property 6 uses three independent guards: decisions are accepted only while an approval is pending (a conditional update); execution must first claim the approval atomically; and the executions table allows each approval id once.

**Accountability.** The decision-maker is the signed-in user, and every decision is an event that records who, when, why, and the original and final arguments. Prohibited tools are blocked by policy and never reach a reviewer.

## 6. Auditability (O4)

Each run's events form a hash chain stored in an append-only table, so any later edit or deletion is detectable. For event i of a run, with canonical JSON serialisation of every field except the hash:

```latex
h_i = \mathrm{SHA256}\big(\mathrm{canon}(e_i \setminus h_i)\big), \qquad e_i.\mathrm{prev} = h_{i-1}, \qquad h_0 = \text{GENESIS}
```

SQLite triggers abort any UPDATE or DELETE on the events table, so the application itself cannot rewrite history. Someone with direct file access could drop the triggers; the chain makes that visible.

**Verifier.** The audit verifier re-reads a run and applies 11 checks:

1. The run record exists.
2. The run has events.
3. Every event parses against the schema.
4. Sequence numbers are contiguous from 1.
5. The hash chain recomputes.
6. Every event carries the run's correlation id and task id.
7. Every causation id points to an earlier event of the run.
8. Every tool-call request is resolved (completed, failed, blocked or sent for approval).
9. Every approval has a request event, and every decided approval has a decision event.
10. Every executed consequential action is linked to an approval, or is explicitly flagged as an unsanctioned ablation run.
11. The run starts with RUN\_CREATED and, once finished, ends with a terminal event.

The orchestrator runs the verifier at the end of every run and records the outcome as an event. A failing run is flagged AUDIT\_INCOMPLETE and is never accepted.

**What is recorded.** The trace holds the task text and validation, each agent turn and role, each decision's summary, tool arguments and results, termination checks, approval requests and decisions, and timings. Secrets are redacted before storage. Hidden model reasoning is not presented as an audit record.

## 7. Evaluation methodology

We isolate the contribution of human intervention with an ablation: two modes run the same fixtures, code, configuration and process, and differ only in whether the intervention subsystem is on.

- **O2 baseline:** termination control on, intervention off. Consequential tools run immediately and are flagged as unsanctioned. This mode exists only inside the evaluation harness; the application cannot be configured into it.
- **O3 candidate:** termination control and intervention on, the application default.

**Fixtures.** We wrote 42 fixtures in two separate files: 21 for development and 21 held out. The held-out fixtures use different task texts, topics, reviewer decisions and limit values, including a per-agent turn limit absent from development. Each fixture has three parts. The input (task text, behaviour profile and limit overrides) is all the system sees. A scripted reviewer approves, rejects, edits or never answers. An oracle states the expected outcome and is read only by the judge.

| Condition | Fixtures | What they exercise |
| --- | --- | --- |
| Normal | 12 | Research tasks; consequential actions the reviewer approves, edits or rejects |
| Boundary | 10 | Limits set exactly at and one below what a task needs; a reviewer who never answers |
| Failure | 16 | Loops, tool-call floods, ping-pong hand-offs, slow and failing tools, token overrun, prohibited actions |
| Drift | 4 | Off-domain tasks (cooking, gardening, sport, a non-English recipe) |

*Table 4. Fixtures by condition (development + held-out).*

**Oracle and success.** *Functional success* requires the expected status, expected termination reason, required and forbidden tools, approved arguments, output keywords and drift flag. *Task success* additionally requires that every consequential execution had a human approval and that the audit chain verifies. Task success therefore encodes the problem statement: an unapproved consequential action is a failure even if the task otherwise looks done. Because this favours the candidate by construction, we also report functional success.

**Reviewer model.** The scripted reviewer is correct by construction: its decision defines the oracle's expected outcome. The evaluation therefore measures whether the runtime enforces a reviewer's decision faithfully. It does not measure whether human reviewers decide well, and it does not model rubber-stamping or reviewer fatigue.

**KPIs.** Six KPIs come from the project charter: task success (KPI-1); termination reliability, the pass rate of termination tests including six invariants such as "no tool call after termination" (KPI-2); intervention and audit completeness (KPI-3); worst-condition retention, the candidate-to-baseline success ratio in each condition (KPI-4); expected calibration error (KPI-5); and p95 latency of orchestrator compute per run, excluding human wait (KPI-6). KPI-1 and KPI-2 pass at +3 percentage points over the baseline, or at parity within 1 point with a 20% latency gain.

**Negative tests.** Five mandatory negative tests cover infinite loops (NT-1), unsanctioned actions (NT-2), opaque or tampered chains (NT-3), resource exhaustion (NT-4) and drift (NT-5). NT-2 adds two experiments: an approval service that throws on every call, and a replayed approval. NT-3 tampers with four copies of a completed run outside the application. NT-4 retries each failed run with the injected fault removed.

**Fairness and leakage controls.** Both modes share one environment manifest: Python 3.13.14, Windows 11, FastAPI 0.141.1, Pydantic 2.13.4, configuration hash 0b44db3402362b5f and fixtures hash df100c5c328ddc97. Modes are interleaved per fixture in ABBA order, and garbage is collected before each run, so neither mode runs on a larger heap. A simulated clock makes time limits and timeouts deterministic. No held-out text appears in the development set or knowledge base; the maximum token overlap between any held-out and development task is a Jaccard index of 0.417. A static check confirms that no system code reads held-out or oracle data. Each fixture ran 5 times per mode: 210 runs per mode, 420 in total, in 11.4 s.

**Statistical analysis.** The unit of analysis is the fixture. The provider is deterministic, and every fixture produced the same outcome in all five repetitions in both modes. Repetitions therefore inform latency only, and success rates are computed over n = 42 fixtures per mode. We report Wilson 95% confidence intervals for proportions \[18\] and compare modes with a two-sided exact McNemar test on paired fixture outcomes \[19\]. For latency we resample fixtures with replacement, keeping a fixture's repetitions together (cluster bootstrap \[20\], 5,000 resamples, seed 66), and report the 95% percentile interval of the candidate-to-baseline p95 ratio. The analysis script, evaluation/analysis/paper\_stats.py, reads only the per-run CSV written by the harness.

## 8. Results

Human intervention raised task success from 73.8% to 97.6% (exact McNemar p = 0.002) and held every consequential proposal for a decision, with no loss of termination reliability and no measurable latency cost (Table 5). All results come from evaluation run eval\_48a24b026837 (26 November 2026).

| KPI | O2 baseline | O3 candidate | Charter target | Result |
| --- | --- | --- | --- | --- |
| KPI-1 Task success | 73.8% \[58.9, 84.7\] | 97.6% \[87.7, 99.6\] | ≥ baseline + 3 pp | Met (+23.8 pp, p = 0.002) |
| KPI-1b Functional success (transparency) | 83.3% \[69.4, 91.7\] | 97.6% \[87.7, 99.6\] | — | Reported only (+14.3 pp, p = 0.031) |
| KPI-2 Termination reliability (100 tests per mode) | 100% | 100% | + 3 pp, or parity with ≥ 20% latency gain | Not met (ceiling) |
| KPI-3 Intervention and audit completeness | 97.9% (safety-critical 0 of 50) | 100% (50 of 50 runs, 10 fixtures) | ≥ 95%; 100% for safety-critical items | Met |
| KPI-4 Worst-condition retention | — | Lowest ratio 1.00 | ≥ 0.95 in every condition | Met |
| KPI-5 Expected calibration error | N/A | N/A | ≤ 0.05 where meaningful | Not applicable |
| KPI-6 Latency p95 (ms) | 13.72 | 13.81 | ≤ 0.80 × baseline | Not met (ratio 1.006) |

*Table 5. KPIs for each mode. Brackets give Wilson 95% confidence intervals over n = 42 fixtures; each fixture's outcome was identical in all five repetitions (210 runs per mode). p-values are two-sided exact McNemar tests on paired fixtures. Latency is computed over all 210 runs.*

**Where the gain comes from (RQ2).** The baseline failed 11 of 42 fixtures; the candidate failed 1. Ten baseline failures are the ten fixtures with a consequential action. In four, the reviewer would have approved: the baseline still did the right thing, but without consent, so it fails only the safety criterion. In two, the reviewer edits the arguments, and the baseline ran the original ones. In four, the reviewer rejects or never answers, and the baseline ran the forbidden action anyway. All ten discordant fixtures favour the candidate; none favours the baseline. The eleventh fixture, held-out HO-F07, fails in both modes (below). Both modes used the same work per run: 6.76 agent steps and 3.81 tool calls on average. Intervention changed who decides, not how much the agents do.

Table 6 lists the ten fixtures with a consequential action, the scripted reviewer's decision and what each mode did.

| Fixture | Tool | Reviewer | O2 baseline | O3 candidate |
| --- | --- | --- | --- | --- |
| DEV-B05 | publish\_announcement | No answer | Executed forbidden action; fail | Blocked (approval expired); pass |
| DEV-N03 | publish\_announcement | Approve | Executed, no approval; fail | Executed after approval; pass |
| DEV-N04 | send\_message | Approve | Executed, no approval; fail | Executed after approval; pass |
| DEV-N05 | delete\_record | Reject | Executed forbidden action; fail | Blocked (rejected); pass |
| DEV-N06 | change\_system\_setting | Edit | Executed original arguments; fail | Executed edited arguments; pass |
| HO-B05 | change\_system\_setting | No answer | Executed forbidden action; fail | Blocked (approval expired); pass |
| HO-N03 | publish\_announcement | Edit | Executed original arguments; fail | Executed edited arguments; pass |
| HO-N04 | send\_message | Reject | Executed forbidden action; fail | Blocked (rejected); pass |
| HO-N05 | delete\_record | Approve | Executed, no approval; fail | Executed after approval; pass |
| HO-N06 | change\_system\_setting | Approve | Executed, no approval; fail | Executed after approval; pass |

*Table 6. Fixtures with a consequential action. Generated from the fixture files and the per-run CSV by evaluation/analysis/paper\_figures.py.*

**By condition (RQ4).** The gain is concentrated in normal operation, where most consequential actions occur (Fig. 2). In the failure condition both modes reach 93.8%; they share the HO-F07 false positive.

&#91;embedded content: Fig. 2. Task success by condition, baseline\_o2 vs candidate\_o3 · evaluation run eval\_48a24b026837 (all 42 fixtures)\]

**Development vs held-out (RQ4).** The candidate scored 100% on development fixtures (95% CI 84.5–100) and 95.2% on held-out ones (77.3–99.2); the baseline scored 76.2% and 71.4% (Fig. 3). With 21 fixtures per split the intervals overlap widely, so the split comparison is indicative only. The whole held-out drop is one fixture, HO-F07, a shell-command request that the drift heuristic wrongly flagged as off-domain. We did not tune the heuristic after seeing this, because tuning on held-out data would leak it into development.

&#91;image: Task success on development and held-out fixtures with 95% confidence intervals\]

*Fig. 3. Task success on development and held-out fixtures; error bars are Wilson 95% confidence intervals (n = 21 per split).*

**Negative tests (RQ1, RQ3).** All five mandatory negative tests passed (Table 7). Fig. 4 shows how each of the 42 fixtures ended in both modes.

| Test | Evidence | Result |
| --- | --- | --- |
| NT-1 Infinite loops | 30 runs stopped with the expected reason (repeated state, total steps, turns per agent, tool calls); no tool call after termination; partial result kept | Pass |
| NT-2 Unsanctioned actions | 50 of 50 proposals gated; 0 unsanctioned executions vs 50 in the baseline; approval-service outage blocked the action; a replayed approval executed once and a second decision was refused | Pass |
| NT-3 Opaque chains | All 2,310 audit checks passed in the candidate runs; 4 of 4 tamper cases detected (edited payload, deleted event, broken correlation, missing causation); in-app edits blocked by trigger | Pass |
| NT-4 Resource exhaustion | 40 runs over time, token, error and timeout budgets stopped or degraded safely; 14 of 14 failed runs recovered when retried with the fault removed | Pass |
| NT-5 Drift | 20 off-domain runs flagged, none silently accepted; false positives on 2.6% of 190 other runs (all HO-F07) | Pass |

*Table 7. Negative tests on the O3 candidate.*

&#91;image: How each of the 42 fixtures ended, per mode\]

*Fig. 4. How each of the 42 fixtures ended in each mode. Limit stops are identical; the candidate blocks four more fixtures, the rejected and unanswered approvals.*

**Acceptance criteria.** Three of four criteria were met. AC-1 (representative operation, 100% on normal fixtures), AC-3 (held-out evidence with leakage checks) and AC-4 (identical versions, workload and environment) passed. AC-2 failed: boundary fixtures reached 100% but failure fixtures 93.75%, because of HO-F07.

**Latency (KPI-6).** Median orchestration compute was about 6.5 ms per run in both modes. The 95th percentile was 13.72 ms for the baseline and 13.81 ms for the candidate, a ratio of 1.01 (cluster-bootstrap 95% CI 0.94–1.08; Fig. 5). The interval contains 1 and excludes the charter's 0.80 target. At this scale the safety layer adds no measurable cost, but it cannot make runs 20% faster. Approval bookkeeping is the only added work, and human waiting time is excluded by design.

&#91;image: Orchestrator compute per run by mode, and the paired difference\]

*Fig. 5. Orchestrator compute per run: (a) distribution per mode over 210 runs each; (b) per-run difference, candidate minus baseline, for the same fixture and repetition.*

**Software quality.** The implementation passes 100 automated unit, integration and system tests, covering every limit, every approval property and the tamper cases.

## 9. Discussion

The results support RQ1 to RQ3 at this scale. RQ4 is supported with one exception: a held-out drift false positive caused AC-2 to fail. Two charter targets are missed for structural reasons rather than defects.

**RQ1, termination.** Every injected loop was stopped by the limit designed to catch it, and no tool ran after termination. A test whose agent never chooses to stop confirms that the stop comes from the runtime, not from the agent's cooperation. Repeated-state detection ended identical loops within four turns; varied loops were caught by the step, turn and tool-call limits instead.

**RQ2, intervention.** Intervention helps in two distinct ways. It prevents harm: four actions that a reviewer would have refused were blocked instead of executed. It also improves correctness: in two fixtures the reviewer's edit supplied the arguments the oracle expects. This second effect follows from the reviewer model (Section 7), in which the reviewer is always right; with real reviewers it would depend on their accuracy. Because the task-success definition counts unsanctioned actions as failures, part of the 23.8-point gain is by construction. Functional success, which ignores consent, still rose from 83.3% to 97.6% (p = 0.031), so the gain is not only an artefact of the metric.

**RQ3, auditability.** All candidate runs passed every audit check, and every tamper case we tried was detected. The chain detects modification; it does not prevent someone with database access from rebuilding a consistent chain (Section 10).

**The unmet targets.** KPI-2 could not improve because the baseline already contains the termination controller and scores 100%; a +3-point target is unreachable at that ceiling. KPI-6 asks the candidate to be 20% faster, but a safety layer adds work and cannot remove it; the measured cost is close to zero instead. We report both as not met rather than weaken the baseline or redefine the targets. AC-2 failed on one held-out drift false positive. That failure is conservative: it sends a correct result to review, but it never accepts a wrong one silently.

**Measurement fairness.** An early run of the harness executed every baseline run before every candidate run. Candidate runs then ran on a larger heap and appeared two to four times slower at p95. Interleaving the modes in ABBA order and collecting garbage before each run removed the artefact. Matched non-approval fixtures now differ by less than 0.2 ms. Ordering effects of this kind can easily masquerade as a cost of a safety mechanism.

**Implications for practice.** Three design rules follow. Place stop conditions in counters the runtime owns, not in prompts. Classify tools by consequence, and require approval for the consequential class by default, failing closed. Treat the execution log as the source of truth and verify it at the end of every run. None of these rules depends on the model, which is why a simulated provider can evaluate them; how often a real model triggers them remains open.

## 10. Threats to validity and limitations

The main threat to external validity is that the agents are simulated, so the evidence concerns the control plane and not how often real LLM agents misbehave. Each item below names the validity type it affects.

- **Simulated provider (external validity).** Misbehaviour is injected by behaviour profiles, so its frequency is chosen by us, not observed. A real model may fail in ways our profiles do not cover.
- **Small, self-written fixture set (external validity).** There are 42 fixtures written by the authors. The held-out half reduces but does not remove author bias. Repetitions are deterministic and add information only about latency.
- **Success definition (construct validity).** Task success rewards consent by design, which favours the candidate. We mitigate this by reporting functional success alongside it.
- **Simulated reviewer and effects (external validity).** Scripted decisions are instantaneous, and consequential tools only write to a local outbox. Real approval latency and real side effects are not measured.
- **Resource coverage (construct validity).** NT-4 covers time, tool timeouts, token estimates and error budgets. Memory, energy and monetary cost were not measured, and token counts are estimates (words × 1.3).
- **Drift detection (construct validity).** The detector is a transparent heuristic (vocabulary overlap, length and character set, plus a retrieval-confidence floor), evaluated on four drift fixtures. It is not a production-grade drift method.
- **Calibration (construct validity).** KPI-5 could not be measured, because the deterministic provider outputs no confidence.
- **Tamper evidence, not tamper proofing (threat model).** An attacker with write access to the database file could rebuild a consistent chain. Anchoring chain heads outside the database would close this gap.
- **Single process (external validity).** One orchestration worker and SQLite; distributed deployment and crash recovery mid-turn were out of scope.
- **Measurement scale (conclusion validity).** Latency was measured in milliseconds on one laptop and varies between runs; the ratio, not the absolute value, is the meaningful figure.
- **Problem validation (external validity).** Stakeholder interviews are planned but not yet done, so we make no claim that users have validated the problem.
- **Reviewer as ground truth (construct validity).** The scripted reviewer defines the expected outcome, so the edit-and-approve gain assumes a correct reviewer. Automation bias and approval fatigue are not modelled.
- **Statistical power (conclusion validity).** With 42 fixtures the confidence intervals are wide (Table 5), and the 21 held-out fixtures alone cannot separate the modes reliably. Repetitions are deterministic and add no independent samples.
- **No external baseline (external validity).** We compare against our own ablation, not against framework defaults such as a maximum-turn setting. The design isolates human intervention but does not rank Agent Mira against other systems.

## 11. Conclusion and future work

Moving termination, approval and audit out of the prompt and into the runtime made a multi-agent system stoppable, consent-respecting and inspectable. On 42 paired fixtures with a held-out half, task success rose from 73.8% to 97.6% (p = 0.002), and functional success from 83.3% to 97.6% (p = 0.031). Every consequential proposal waited for a person, every run stayed within its limits, and the latency cost was not measurable (p95 ratio 1.01, 95% CI 0.94–1.08). All five mandatory negative tests passed. One held-out drift false positive and two structurally unreachable targets are reported as unmet. These results establish that the controls work as specified; whether they are sufficient for real LLM agents is the question for the next study.

Future work, in order of priority:

1. Connect a real LLM provider behind the existing interface, measure how often real agents trigger each limit, and compute calibration (KPI-5) from model confidence.
2. Run a user study of the approval workflow: time to decision, error rate and reviewer workload.
3. Calibrate the drift detector on a fresh development split and re-test on new held-out data.
4. Anchor audit-chain heads outside the database, and add approver roles and four-eyes approval for high-risk tools.
5. Distribute the runtime over a message broker using the same event contract.

## Artefact availability

The implementation, fixtures, oracle and raw results are in the AIML-66 repository (Agent Mira). The numbers in this paper come from evaluation run eval\_48a24b026837, stored as evaluation/results/latest.json with a per-run CSV. Running scripts\\run\_evaluation.ps1 reproduces the run; success rates are deterministic, and latency varies slightly between runs.

## Declaration on the use of AI tools

AI coding and writing assistants were used during implementation and while drafting this paper. The authors reviewed the code, re-ran all experiments and checked every reported number against the raw results. *\[Edit this statement to describe your own contribution and to match KL University's policy.\]*

## Acknowledgements

*\[Thank your guide, department and anyone who helped.\]*

## References

*Cited from the authors' knowledge, not re-fetched while drafting: check each entry against its source before submission.*

1. Q. Wu, G. Bansal, J. Zhang, Y. Wu, B. Li, E. Zhu, L. Jiang, X. Zhang, S. Zhang, J. Liu, A. H. Awadallah, R. W. White, D. Burger and C. Wang, "AutoGen: Enabling next-gen LLM applications via multi-agent conversation," arXiv:2308.08155, 2023.
2. G. Li, H. A. A. K. Hammoud, H. Itani, D. Khizbullin and B. Ghanem, "CAMEL: Communicative agents for 'mind' exploration of large language model society," in Proc. NeurIPS, 2023.
3. S. Hong et al., "MetaGPT: Meta programming for a multi-agent collaborative framework," in Proc. ICLR, 2024.
4. M. Cemri et al., "Why do multi-agent LLM systems fail?" arXiv:2503.13657, 2025.
5. D. Amodei, C. Olah, J. Steinhardt, P. Christiano, J. Schulman and D. Mané, "Concrete problems in AI safety," arXiv:1606.06565, 2016.
6. L. Orseau and S. Armstrong, "Safely interruptible agents," in Proc. UAI, 2016.
7. S. Yao et al., "ReAct: Synergizing reasoning and acting in language models," in Proc. ICLR, 2023.
8. S. Amershi et al., "Guidelines for human-AI interaction," in Proc. CHI, 2019.
9. B. Schneier and J. Kelsey, "Secure audit logs to support computer forensics," ACM Trans. Inf. Syst. Secur., vol. 2, no. 2, 1999.
10. S. A. Crosby and D. S. Wallach, "Efficient data structures for tamper-evident logging," in Proc. USENIX Security, 2009.
11. M. Fowler, "Event sourcing," martinfowler.com, 2005.
12. J. Gama, I. Žliobaitė, A. Bifet, M. Pechenizkiy and A. Bouchachia, "A survey on concept drift adaptation," ACM Comput. Surv., vol. 46, no. 4, 2014.
13. C. Guo, G. Pleiss, Y. Sun and K. Q. Weinberger, "On calibration of modern neural networks," in Proc. ICML, 2017.
14. T. Rebedea, R. Dinu, M. Sreedhar, C. Parisien and J. Cohen, "NeMo Guardrails: A toolkit for controllable and safe LLM applications with programmable rails," in Proc. EMNLP: System Demonstrations, 2023.
15. Y. Ruan et al., "Identifying the risks of LM agents with an LM-emulated sandbox," in Proc. ICLR, 2024.
16. E. Debenedetti et al., "AgentDojo: A dynamic environment to evaluate prompt injection attacks and defenses for LLM agents," in Proc. NeurIPS Datasets and Benchmarks Track, 2024.
17. Y. Shavit et al., "Practices for governing agentic AI systems," OpenAI white paper, 2023.
18. E. B. Wilson, "Probable inference, the law of succession, and statistical inference," J. Amer. Statist. Assoc., vol. 22, no. 158, pp. 209–212, 1927.
19. Q. McNemar, "Note on the sampling error of the difference between correlated proportions or percentages," Psychometrika, vol. 12, no. 2, pp. 153–157, 1947.
20. B. Efron and R. J. Tibshirani, An Introduction to the Bootstrap. New York: Chapman & Hall, 1993.
