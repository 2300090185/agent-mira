# Deliverables D1–D7 — evidence manifest

| Deliverable | Status | Evidence |
|---|---|---|
| **D1** Problem charter, requirements, system boundary, architecture, source-to-claim map | Done (stakeholder approval **pending**) | `docs/problem_validation.md`, `docs/requirements.md`, `docs/architecture.md` |
| **D2** Reproducible O2 termination reference, fixtures, oracle, tests, baseline, resource profile | Done | `termination/controller.py`, `data/fixtures/*`, `evaluation/oracle.py`, `test_termination.py`, `baseline_o2` in `evaluation/results/latest.json` (latency, steps, tool calls) |
| **D3** Independently testable O3 intervention, rationale, comparative evidence, limitations | Done | `approvals/`, `tools/gateway.py`, `test_approvals.py`, KPI-1/KPI-3/NT-2, `docs/limitations.md` |
| **D4** Complete system: configuration, interfaces, telemetry, degraded operation, recovery | Done | `configs/`, REST API + dashboard, events/metrics/notifications, `timeout_degrade` scenario, recovery records |
| **D5** Acceptance harness: AC-1…AC-4, KPIs, all negative tests | Done (AC-2 **FAIL** reported) | `evaluation/harness.py`, `evaluation/reports/latest.md` |
| **D6** Versioned repository, evidence manifest, install/operating guide, API docs, reproducibility | Done | Git repository, this file, `README.md`, `docs/api.md`, `/docs`, pinned `backend/requirements.txt`, environment manifest in results |
| **D7** Final report, poster, portfolio case study, demo-video plan, logs, contribution/viva evidence | **Partially done** | `PRESENTATION_GUIDE.md`, `DEMO_SCRIPT.md`, `docs/viva_questions.md`; poster, final report and video plan outlines below; the team must fill in individual contributions |

## Demo video plan (about 4 minutes)

1. 0:00 Title + problem (slides 1–2).
2. 0:30 Screen recording: Demo A (normal run) at 1.0× speed.
3. 1:15 Demo B (loop stopped) with zoom on the termination callout.
4. 1:50 Demo C (pause → Approval Center → edit & approve → completed; show rejection history).
5. 2:50 Demo D (trace filters, audit verification).
6. 3:20 Evaluation page (KPI table, negative tests) + limitations.
Record with the Windows Game Bar (Win+G) or OBS at 1920×1080, browser zoom 110 %.

## Poster content (A1, three columns)

* **Left:** problem (3 risks), objectives O1–O5, architecture diagram.
* **Centre:** O2 limits table, O3 approval lifecycle diagram, O4 event contract + hash-chain sketch, one dashboard screenshot.
* **Right:** KPI table (with NOT MET items), negative tests, limitations, future work, QR code to the repository.

## Final report outline

1. Introduction · 2. Background (multi-agent LLMs, AutoGen, HITL, audit) · 3. Problem and requirements · 4. Architecture and design decisions · 5. Implementation (modules) · 6. Evaluation methodology · 7. Results · 8. Discussion (KPI-2 ceiling, KPI-6, AC-2 finding, bias of the success definition) · 9. Limitations and future work · 10. Conclusion · Appendices: API, fixtures, test list, environment manifest.

## Individual contribution log (to be completed by the team)

| Member | Modules / documents | Evidence (commits, files) |
|---|---|---|
| _name_ | | |

## Logs and raw evidence

* Run events: the `events` table in `data/aiml66.db`, viewable on the Execution Traces page or `GET /api/runs/{id}/events`.
* Evaluation raw data: `evaluation/results/eval_*.json`, `eval_*_runs.csv` (one row per run).
* Test output: `scripts\run_tests.ps1`.
