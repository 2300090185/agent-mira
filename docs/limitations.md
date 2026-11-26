# Limitations and future work — AIML-66

## Honest limitations

1. **No real language model.** Agents use `DeterministicProvider`, a rule-based simulation with a 26-document local knowledge base. Agent "misbehaviour" (loops, floods, ping-pong, naive retries) is injected through behaviour profiles. The results show that the **controls** work, not how a real LLM behaves.
2. **Simulated side effects.** `publish_announcement`, `send_message`, `delete_record` and `change_system_setting` only insert rows into the local `outbox` table.
3. **Basic accounts only.** Sign-up/sign-in with hashed passwords, sessions and three roles exist. Sign in with Google is available once an OAuth client is configured (tested offline only). There is no email verification for password accounts, password reset, multi-factor authentication or "approver ≠ requester" rule. Any signed-in user can decide approvals. All users share one workspace (runs are not private per user). Expert requests are stored but **no email/SMS is sent**: experts contact people themselves. The site is verified on localhost only, not deployed to the internet.
4. **Single process.** One orchestration worker thread; SQLite; no horizontal scaling or crash-resume of an in-flight turn (paused runs do survive restarts, because their state is persisted).
5. **Tool timeouts use threads.** A timed-out tool thread may keep running in the background. Only read-only simulated tools can be slow, so no side effect results.
6. **Tamper evidence, not tamper proofing.** Someone with write access to the database file could rebuild a consistent hash chain. Anchoring periodic chain heads outside the database (e.g. a signed log) is future work.
7. **Drift detection is a heuristic** (vocabulary, length, charset, retrieval floor) evaluated on 4 drift fixtures. It produced one false positive on held-out data (HO-F07), which fails AC-2.
8. **KPI coverage.** KPI-5 (ECE) is N/A. Memory, energy and cost are not measured (NT-4 covers time, timeout, token and error budgets only). Token counts are estimates (words × 1.3).
9. **Evaluation scale.** 42 developer-written fixtures. The baseline is an ablation of the same system, not an external system. Repetitions are deterministic.
10. **O1 stakeholder validation is pending.**
11. **Frontend.** Vanilla JS instead of React + TypeScript (chosen for zero-build reliability); there are no automated browser tests, only API-level tests plus manual browser verification.

## Future work

* Plug a real LLM provider into `AgentProvider` (keys from the environment only). Measure misbehaviour frequency and ECE from model confidence.
* Email verification and password reset, per-organisation workspaces, approver-role restrictions, four-eyes approval for high-risk tools, and notifications by email or chat.
* Use an external event broker (Redis Streams / Kafka) behind the same event contract; add OpenTelemetry export.
* Learned or statistical drift detection (embedding distance, PSI) calibrated on fresh splits.
* Signed and externally anchored audit chain heads.
* React + TypeScript dashboard with component tests and Playwright end-to-end tests.
* A user study of the approval workflow (time to decision, error rate).
