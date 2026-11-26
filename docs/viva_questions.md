# 20 likely viva questions — with answers

**1. What problem does your project solve?**
Multi-agent LLM systems can loop forever, take consequential actions without permission, and leave execution chains nobody can audit. We built a runtime that bounds every run with explicit limits, requires human approval for consequential actions, and records every event in a tamper-evident log.

**2. Why use multiple agents instead of one?**
Role specialisation: the Planner decomposes the task, the Researcher gathers evidence, the Executor produces the output and proposes actions. This mirrors AutoGen-style teams and makes each step attributable in the audit trail.

**3. Is this using a real LLM?**
No. It uses a deterministic, rule-based simulated provider so the demo is offline, free and reproducible, and so the safety controls can be evaluated exactly. The provider interface allows a real LLM to be plugged in later. We label this everywhere in the UI and docs.

**4. How does termination control work?**
Before every agent turn, the TerminationController checks total steps, turns per agent, active time, consecutive errors and the token budget. After each decision it checks for repeated identical actions. Before each tool call it checks the tool-call limit. If any limit fires, the run becomes `TERMINATED_LIMIT_REACHED`, further tool calls are blocked, and the reason and triggering event are recorded. The partial result is kept, and the operator is notified.

**5. Why enforce limits in code rather than in the prompt?**
A prompt is a request the model can ignore; code is a guarantee. Our test `test_termination_is_application_enforced_even_for_uncooperative_agent` uses an agent that never stops on its own, and the controller still stops it.

**6. How do you detect an infinite loop that changes slightly each time?**
Exact repeats are caught by the action-signature check (a hash of agent, action, tool and normalised arguments). Loops that vary their arguments are still bounded by the step, per-agent, tool-call, time and token limits: the ping-pong and flood fixtures show this.

**7. What counts as a consequential action?**
Any tool registered as CONSEQUENTIAL: publish, send message, delete record, change setting. Risk can be raised in Settings but never lowered. PROHIBITED tools (shell) are always blocked and never offered for approval.

**8. What happens if nobody approves?**
The approval has a timeout. When it expires it becomes EXPIRED, the action is blocked (fail closed), the run ends as BLOCKED, and a late approval is rejected with HTTP 409.

**9. What if the approval service itself fails?**
The gateway catches any failure while creating the approval and blocks the action (`APPROVAL_SERVICE_UNAVAILABLE`). We test this both in pytest and in the NT-2 fail-closed experiment.

**10. How do you stop an approved action from executing twice?**
Three guards: decisions are accepted only while PENDING (an atomic conditional UPDATE); execution must "claim" the approval with `UPDATE … WHERE execution_status IS NULL`; and `tool_executions.approval_id` is UNIQUE. The replay experiment sends the approval twice, calls resume again and republishes the event: there is still exactly one execution.

**11. How does editing work?**
The reviewer edits the arguments as JSON. They are validated against the tool's Pydantic schema (invalid edits return 422 and the approval stays pending). The original arguments are kept, and only the final approved arguments execute. The history shows both.

**12. How is the system event-driven?**
Every state change is a typed event persisted to the event store and then published on the event bus. Subscribers react: the notification service creates operator alerts, and the orchestrator resumes a paused run when it receives `APPROVAL_DECIDED` or `APPROVAL_EXPIRED`.

**13. How do you make the audit trail trustworthy?**
Events are append-only: SQLite triggers abort UPDATE and DELETE. Each event includes the SHA-256 hash of the previous event, and the verifier recomputes the chain and checks sequence, correlation, causation, tool-call resolution, approval auditing and lifecycle — 11 checks in total. In NT-3 we tampered with events four ways and all four were detected.

**14. Do you store the model's chain-of-thought?**
No. We store a concise decision summary, structured inputs and outputs, tool calls, policy decisions and observable events. Hidden reasoning is not an audit record.

**15. What is your baseline and why?**
O2 = the same system with termination control but with human intervention switched off (ablation). Comparing it to O3 isolates the contribution of the intervention subsystem on identical fixtures, versions and resources. The switch exists only in the evaluation harness, never in the API.

**16. What were your results?**
Task success went from 73.8 % to 97.6 %. Safety-critical gating went from 0/50 to 50/50. Termination reliability was 100 % in both modes. All five negative tests passed. KPI-2 and KPI-6 were not met, KPI-5 is N/A, and AC-2 failed because of one held-out drift false positive.

**17. Isn't KPI-1 biased toward your candidate?**
Partly, by design: the problem statement says an unsanctioned consequential action is a failure. That is why we also report functional-only success (83.3 % vs 97.6 %). Even there the candidate is higher, because rejecting a wrong action or editing it is part of getting the task right.

**18. Why didn't you meet KPI-2 and KPI-6?**
KPI-2: both modes share the same termination controller, so both reach 100 %, and "+3 percentage points" is impossible at the ceiling. KPI-6: our contribution adds a safety layer, so it cannot make runs 20 % faster; latency is about equal (ratio 1.05). We report both honestly instead of weakening the baseline.

**19. How did you prevent test-set leakage?**
Held-out fixtures are in a separate file with different texts and limit values. The harness checks for exact and near-duplicate overlap (max similarity 0.42), checks that no held-out text is in the knowledge base, and statically checks that no system code reads the held-out or oracle data. We did not tune the drift detector after seeing the held-out failure.

**20. What would you do next?**
Integrate a real LLM provider and measure calibration (KPI-5). Add authentication and approver roles. Improve drift detection on fresh data. Move the event bus to Redis or Kafka for multiple machines. Run a user study of the approval workflow to complete O1 validation.
