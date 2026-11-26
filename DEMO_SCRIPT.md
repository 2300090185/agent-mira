# DEMO_SCRIPT — 3 to 5 minute live demonstration

## Before you present (10 minutes earlier)

```powershell
cd C:\AIML-66
powershell -ExecutionPolicy Bypass -File scripts\start_backend.ps1 -Fresh
```

In a second terminal:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\seed_demo.ps1
powershell -ExecutionPolicy Bypass -File scripts\run_evaluation.ps1 -Repetitions 5
```

Open <http://127.0.0.1:8000> (the public website). Sign in later from `/signin` using the demo accounts in `docs/DEMO_ACCOUNTS.md`. Set browser zoom to 110–125 % for the projector, and keep <http://127.0.0.1:8000/docs> in a second tab.
Check: the Overview shows about 11 runs, the **Approval Center** badge shows **1 pending** (left on purpose for the live approval), and the Evaluation page shows measured KPIs.

---

## Opening — The platform (about 45 s)

1. Show the **home page**. In the **Try it** preview, pick *Publish (needs you)* → **Run** → click **Reject** to show that nothing is published. Then pick *Runaway loop* to show the stop. Then scroll through services and the live counts.
2. Scroll to **Talk to an expert**, fill in the form as a visitor, and submit. Point out the reference number (e.g. *REQ-1008*).
3. **Sign in** → click the demo button **expert: Asha**. You land in the platform.
4. Open **Expert Desk**: the new request is at the top with contact details. Click **Assign to me** to show the status change and activity log. Mention that seven sample requests show every stage.
5. Optional: sign out, then sign in as **client: Priya** → **Talk to an expert** shows only her own requests, and the Expert Desk is not visible to clients.

## Demo A — Normal multi-agent collaboration (about 60 s)

1. **New Task** → click preset **DEMO A · Normal multi-agent collaboration** → **Run task**.
2. You land on **Agent Workflow**. Point out:
   * Planner → Researcher → Executor light up in turn; each card shows its last decision summary.
   * The **Termination budget** meters (steps, tool calls, time, tokens) grow live and stay below their limits.
   * The **Live event feed** comes from the persisted event store.
3. When it finishes: the green callout says *Completed within limits, audit verified 11/11*. Show the structured result (findings, sources, limitations).

> Say: "Three agents collaborate through typed events. The orchestrator checks termination limits before every turn and every tool call — in code, not in a prompt."

## Demo B — Infinite-loop protection (about 45 s)

1. **New Task** → **DEMO B · Infinite-loop protection (repeated action)** → **Run task**.
2. The Researcher repeats the same search. After the limit, the run turns **Terminated: limit** with reason **REPEATED_STATE**.
3. Point at: the *Stopped by termination controller* callout, the Researcher card marked *stopped*, *partial result preserved*, and the notification bell.
4. Optional: the seeded **[DEMO B] Step-limit overrun** run shows **MAX_TOTAL_STEPS** for a ping-pong between agents.

> Say: "The agent never decided to stop — the controller did. After termination no further tool call is allowed, the reason and triggering event are recorded, and the run is never reported as a success."

## Demo C — Human approval (about 75 s)

1. **New Task** → **DEMO C · Human approval: publish announcement** → **Run task**.
2. The run pauses: **Awaiting approval** with a purple *Waiting for a human decision* callout. Nothing has executed.
3. Open **Approval Center** (sidebar badge). Show risk **CONSEQUENTIAL**, proposing agent, proposed arguments and the expiry countdown.
4. Type a reason → **Approve**. Return to **Agent Workflow**: the run resumes and completes. The tool execution is marked *human-approved*.
5. **Rejection:** approve or reject the seeded pending item, and show **Decision history**. The seeded `delete_record` was *Rejected* → execution *Blocked* → run status **Blocked**.
6. **Edit:** the seeded `send_message` was *Edited & approved*. Expand *edited* to show the original and approved arguments side by side.
7. Optional: **[DEMO C] Prohibited action (shell)** is blocked by policy and never even offered for approval.

> Say: "Consequential tools always go through the permission gateway. Pending actions never run, rejection blocks, edits run only the approved arguments, timeouts fail closed, and a replayed approval cannot execute twice."

Tip: on any run's **Agent Workflow** page, click **▶ Replay run** to animate the execution-flow diagram step by step, and click a stage to filter the feed. Press **Ctrl+K** to jump to any page, scenario or run.

## Demo D — Audit trace (about 45 s)

1. **Execution Traces** → select the run you just approved.
2. Hover over and click dots in the **Swimlane** (it jumps to that event). Show the header badge **Audit complete 11/11**, then the counters, config version and termination fields.
3. Filter the timeline: *Event type* = `APPROVAL_DECIDED`, then *Agent* = `researcher`, then search `publish`.
4. Expand an event to show `event_id`, `causation_id`, `correlation_id`, the payload and the hash.
5. Scroll to **Audit verification**: hash chain, causation chain, every tool call resolved, approvals audited.

> Say: "Every event is chained to the previous one with SHA-256, and the database refuses updates and deletes. In the evaluation we tampered with events four different ways, and every tamper was detected."

## Demo E — Failure and recovery (about 45 s)

1. **Agent Workflow** → choose the seeded **[DEMO E] Tool timeout → safe degradation → recovery** run (status *Completed (degraded)*).
2. Show: two timeouts (bounded retry), the circuit opening, *Degraded mode* using local data, and the **DEGRADED** flag (requires review).
3. Open its trace: recovery record with failure type, observed behaviour and residual limitation. It links to the recovery run, which shows **Completed**.
4. Live alternative: run **DEMO E · Tool timeout** (about 3 s), then click **↻ Retry as new run (recovery)**.

## Close (about 30 s) — Evaluation page

Show the KPI table and the O2-vs-O3 chart. Say it honestly: "KPI-1 and KPI-3 pass. KPI-2 shows parity at 100 %, so the +3 pp target is impossible (a ceiling effect). KPI-6 is not met, because adding a control layer cannot make runs faster. KPI-5 is N/A for a deterministic provider. All five negative tests pass. AC-2 fails because of one held-out drift false positive, which we did not tune away."

---

## If something goes wrong

| Problem | Recovery |
|---|---|
| Browser shows *API offline* | Restart `scripts\start_backend.ps1`. Data persists in `data\aiml66.db`. |
| No pending approval to show | Pending approvals expire after 60 minutes and fail closed (by design). Run the **publish announcement** preset again; it always pauses for approval. |
| Port 8000 busy | `scripts\start_backend.ps1 -Port 8010` and open that port. |
| Demo data looks messy | Stop the server, `start_backend.ps1 -Fresh`, then `seed_demo.ps1`. |
| Projector too small | Browser zoom; the layout is responsive down to phone width. |
