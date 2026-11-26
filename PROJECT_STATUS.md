# PROJECT_STATUS — AIML-66

_Last updated: 2026-11-26 (end of implementation session)_

## 1. Starting point (audit before changes)

* The workspace was **empty**: no source code, tests, configuration or Git history.
* Elsewhere on the student's machine there are a Review-1 slide deck (`Event-Driven Multi-Agent Coordination - Review 1.pptx`) and a Capstone I report. Neither contains source code. They were not modified.
* Toolchain found: Python 3.13.14 (with FastAPI 0.141.1, Pydantic 2.13.4, Uvicorn 0.54.0, pytest 9.1.1 and httpx 0.28.1 already installed), Node 26, Git 2.50.
* Known environment issue: creating a venv in the session's very long folder path failed (`pip` hit the Windows path-length limit). The project therefore documents a short install path (`C:\AIML-66`) and a global-Python fallback.

**Stack decision:** Python + FastAPI + Pydantic + SQLite. The frontend is a **dependency-free HTML/CSS/JS single-page app served by FastAPI** rather than React + Vite. Reason: it needs one process and one command, has no `npm install` or build step, and works fully offline for tomorrow's presentation. Migrating to React + TypeScript is listed as future work.

## 2. What is implemented

| Area | Status | Evidence |
|---|---|---|
| Event contract, bus, append-only hash-chained store | Done | `backend/app/events/*`, `test_events.py` |
| Orchestrator state machine (pause/resume, retry) | Done | `orchestration/orchestrator.py`, `test_orchestration.py` |
| Planner / Researcher / Executor + simulated provider | Done | `agents/*` |
| Tool registry (allowlist, risk levels), simulated tools, gateway | Done | `tools/*`, `test_gateway_and_policy.py` |
| O2 termination controller (7 limit types) | Done | `termination/controller.py`, `test_termination.py` |
| O3 human approvals (approve/reject/edit, fail-closed, replay-safe) | Done | `approvals/service.py`, `test_approvals.py` |
| O4 audit verifier + trace service + redaction | Done | `audit/*` |
| Drift monitor (heuristic) | Done | `orchestration/drift.py` |
| Recovery records + retry-as-new-run | Done | `orchestration/services.py` |
| REST API (all required endpoints + extras) | Done | `api/routes.py`, `test_api_system.py`, `/docs` |
| Dashboard: 8 pages | Done | `frontend/*`, verified in a browser |
| Evaluation harness (O5), dev + held-out, KPIs, NTs, ACs | Done | `evaluation/harness.py`, `evaluation/results/latest.json` |
| Demo seeding (labelled) | Done | `app/demo/seed.py`, `scripts/seed_demo.ps1` |
| Docs, presentation guide, demo script, viva questions | Done | `docs/`, `PRESENTATION_GUIDE.md`, `DEMO_SCRIPT.md` |

### Sign in with Google

* Google OAuth (PKCE, single-use state, ID-token checks) on /signin and /signup; inactive until `AIML66_GOOGLE_CLIENT_ID/SECRET` are set (docs/GOOGLE_SIGN_IN.md). 12 offline tests. Not yet tried against Google's live servers (needs your OAuth client).

### Platform update (same day)

* Public website (`/`): home page with services, how it works, platform features, live counts, FAQ and a **Talk to an expert** request form.
* **Sign up / Sign in** pages. Accounts use PBKDF2 password hashes, HttpOnly session cookies and sign-in throttling. Roles: client, expert, admin.
* The control center moved to `/app` behind sign-in. New pages: **Talk to an expert** (send and follow requests), **Expert Desk** (experts/admins: assign, status, notes), **Users** (admin: roles). Approval decisions are recorded under the signed-in user.
* More demo data: 5 demo accounts, 7 expert requests at every stage, 22 runs (13 scenarios + 8 everyday tasks). See `docs/DEMO_ACCOUNTS.md`.
* `scripts\start_backend.ps1 -Public` serves the site to other devices on the same network.
* Tests: 88 passed (16 new platform tests). Browser-verified: home (desktop and mobile), visitor request, sign-in as expert, Expert Desk assignment, client "my requests", sign-up with validation.

## 3. Current run commands

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
powershell -ExecutionPolicy Bypass -File scripts\start_backend.ps1      # http://127.0.0.1:8000  and /docs
powershell -ExecutionPolicy Bypass -File scripts\run_tests.ps1          # 100 passed
powershell -ExecutionPolicy Bypass -File scripts\seed_demo.ps1
powershell -ExecutionPolicy Bypass -File scripts\run_evaluation.ps1 -Repetitions 5
```

## 4. Verification performed

* `python -m pytest`: **100 passed** (unit, integration, API system, platform, Google sign-in) - latest run in Documents\AIML-66-Agent-Mira with a fresh `.venv`.
* The evaluation harness ran 42 fixtures × 5 repetitions × 2 modes (420 runs, about 11 s), plus tamper, fail-closed and replay experiments.
* Browser check of the running app: Overview (empty and seeded states), New Task → live Agent Workflow → pause for approval → Approval Center edit-and-approve → completion, Execution Traces, Evaluation, Settings, About, a terminated loop run, mobile width. No console errors.

## 5. Known defects / open items

| # | Item | Severity | Note |
|---|---|---|---|
| 1 | Held-out drift false positive (HO-F07) causes **AC-2 FAIL** | Medium | Deliberately not tuned on held-out data. Future work: calibrate the threshold on a new dev split, then re-test on fresh held-out data. |
| 2 | KPI-2 NOT MET | Expected | Baseline is already 100 %, so "+3 pp" is impossible (ceiling effect). |
| 3 | KPI-6 NOT MET (p95 ratio about 1.0) | Expected | The added control layer cannot make runs 20 % faster. Latency is also noisy at the millisecond scale. |
| 4 | KPI-5 N/A | By design | The simulated provider has no confidence output. The method is documented. |
| 5 | No real LLM integration | Scope | Provider interface + placeholder only (`agents/provider.py`). |
| 6 | O1 stakeholder validation | Pending | No stakeholder evidence was supplied, so none is claimed (`docs/problem_validation.md`). |
| 7 | Accounts are basic (no email verification, password reset or MFA); no emails are sent for expert requests | Local demo | See `docs/limitations.md`. |

## 6. Bugs found and fixed during the session

* The evaluation ran all baseline runs before all candidate runs, so candidates ran on a larger heap and looked about 2–4× slower at p95. Fixed: modes are interleaved per fixture in ABBA order with `gc.collect()` before each run (AC-4 fairness). Measured parity on non-approval fixtures confirms the fix.
* An NT-5 false-positive metric that covered only normal and boundary fixtures could hide a false positive in a failure fixture. It now covers all non-drift fixtures.

## 7. Next steps (after the presentation)

1. Add a real LLM provider behind `AgentProvider` and measure ECE (KPI-5) with its confidence outputs.
2. Re-calibrate the drift detector on a fresh development split, then run new held-out fixtures.
3. Add authentication and role-based approval (approver ≠ requester), and persist the approval queue across machines.
4. Optionally migrate the dashboard to React + TypeScript + Vite.
5. Collect O1 stakeholder evidence (interviews or survey) and update `docs/problem_validation.md`.
