# AIML-66 — Event-Driven Multi-Agent Coordination with Intervention and Termination Control

KL University capstone (Capstone Project I + II) · Specialisation: AI-Driven Language Technologies · Domain: Language and Speech AI · Reference context: [Microsoft AutoGen](https://github.com/microsoft/autogen).

A runnable, local, event-driven multi-agent system (Planner → Researcher → Executor) that controls the classic risks of agent teams:

| Risk | Control in this project | Outcome |
|---|---|---|
| Infinite loops, runaway cost | **Termination controller** enforced in application code: steps, per-agent turns, tool calls, active time, repeated actions, consecutive errors, token budget | O2 |
| Unsanctioned consequential actions | **Permission gateway + human approval queue** (approve / reject / edit), fail-closed timeouts, replay-safe execution, prohibited tools | O3 |
| Opaque, undebuggable execution | **Typed events** on an event bus, **append-only hash-chained event store**, trace explorer, audit verifier | O4 |
| Unproven claims | **Evaluation harness**: dev + held-out fixtures, independent oracle, KPI-1…6, NT-1…5, AC-1…4 | O5 |

It is delivered as a web platform, **Agent Mira**:

| Page | URL | Who |
|---|---|---|
| Public home page: services, how it works, **Talk to an expert** form, FAQ | `/` | Everyone |
| Sign in / Sign up | `/signin`, `/signup` | Everyone |
| Platform (control center): overview, new task, agent workflow, approvals, traces, evaluation, settings | `/app` | Signed-in users |
| Talk to an expert (send and follow your requests) | `/app#/expert` | Signed-in users |
| **Expert Desk**: handle incoming requests (assign, status, notes, contact details) | `/app#/desk` | Experts, admins |
| Users (change roles) | `/app#/users` | Admins |

Interactive features:
* **Home page "Try it" preview:** run a research task, decide on a publish action (approve / edit / reject), or watch a runaway loop get stopped. It runs entirely in the browser and saves nothing.
* **Agent Workflow:** a live execution-flow diagram (Task → Planner → Researcher → Executor → Permission gateway → Human approval → Result). Click a stage or agent to filter the feed; **Replay run** steps through any recorded run with a slider; feed filter chips.
* **Execution Traces:** an interactive swimlane (one dot per event, per agent). Hover for details, click to jump to the event.
* **Overview:** stat cards and run-outcome segments are clickable and open the matching runs.
* **Ctrl+K command palette:** pages, pending decisions, scenarios and recent runs. Approve and reject actions ask for confirmation, and a rejection requires a reason.

Accounts use PBKDF2-hashed passwords and HttpOnly session cookies, plus optional **Sign in with Google** (OAuth with PKCE). Google needs a client ID from Google Cloud Console; see [docs/GOOGLE_SIGN_IN.md](docs/GOOGLE_SIGN_IN.md). Roles are `client` (anyone who signs up), `expert` and `admin`. Approval decisions are recorded under the signed-in user's name. Demo accounts and the demo data are described in [docs/DEMO_ACCOUNTS.md](docs/DEMO_ACCOUNTS.md).

> **Important:** the agents run on a **deterministic, rule-based simulated provider** with a local knowledge base. It is *not* a language model. This keeps the demo offline, free, CPU-only and reproducible. All consequential tools are **simulated** (they only write to a local `outbox` table).

---

## 1. Prerequisites

* Windows 10/11 with PowerShell 5.1+ (VS Code terminal is fine)
* Python **3.11 – 3.13** (tested on 3.13.14) — <https://www.python.org/downloads/> (tick *Add python.exe to PATH*)
* No Node.js, Docker, GPU or API key needed.

> Tip: keep the project in a short path such as `C:\AIML-66`. Very long Windows paths can break `pip` inside a virtual environment.

## 2. First-time installation

```powershell
cd C:\AIML-66
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

This creates `.venv`, installs the direct dependencies from `backend\requirements.txt` constrained to the exact tested versions in `backend\requirements-lock.txt` and copies `.env.example` to `.env`.

Manual alternative:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r backend\requirements.txt
```

## 3. Environment configuration

Nothing is required. Optional variables (see `.env.example`): `AIML66_DB_PATH`, `AIML66_LOG_LEVEL`, `AIML66_CORS_ORIGINS`. Termination limits and policies live in `configs\default_config.json` and can be changed at runtime on the **Settings** page. Never commit `.env`.

## 4. Database initialisation

Automatic. SQLite schema (with append-only triggers) is created on first start at `data\aiml66.db`. To start from an empty database:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start_backend.ps1 -Fresh
```

## 5. Start the backend (also serves the dashboard)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start_backend.ps1
```

Equivalent command: `python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000`

## 6. Start the frontend

The dashboard is static HTML/CSS/JS served by the backend, so there is no separate frontend server. To open it:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start_frontend.ps1
```

## 7. Open the application

* Website (home page): <http://127.0.0.1:8000>
* Sign in: <http://127.0.0.1:8000/signin>. Use a demo account from `docs/DEMO_ACCOUNTS.md`, or sign up.
* Platform: <http://127.0.0.1:8000/app>
* API docs (Swagger UI): <http://127.0.0.1:8000/docs>
* Health check: <http://127.0.0.1:8000/api/health>

## 8. Run the tests

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_tests.ps1
```

Equivalent: `python -m pytest` from the repository root. Last verified result: **100 passed** (unit, integration, API system and platform/auth tests, about 35 s).

## 9. Load demo scenarios and run the evaluation

```powershell
powershell -ExecutionPolicy Bypass -File scripts\seed_demo.ps1
powershell -ExecutionPolicy Bypass -File scripts\run_evaluation.ps1 -Repetitions 5
```

Seeding creates 5 demo accounts (admin, 2 experts, 2 clients), 7 expert requests and 22 agent runs. You can also click **Load demo scenarios** on the Overview page (expert or admin) and **Run evaluation** on the Evaluation page. Seeded records are labelled `[DEMO …]` and `is_demo = 1`. Research KPIs come only from the evaluation harness (`evaluation\results\latest.json`, `evaluation\reports\latest.md`).

## Making the platform reachable from other devices

* **Same Wi-Fi (for example the classroom):** run `powershell -ExecutionPolicy Bypass -File scripts\start_backend.ps1 -Public`. The script prints the address, such as `http://192.168.1.20:8000`. Allow Python through Windows Firewall when asked. Demo-account quick sign-in is hidden from other devices.
* **Internet:** the repository deploys to Render as a Docker web service (`Dockerfile`, `render.yaml`, branch `deploy-render`). The public deployment uses HTTPS-only session cookies, re-seeds demo data on an empty database and locks the admin account with a secret password. Steps and free-tier limits are in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## 10. Troubleshooting

| Symptom | Fix |
|---|---|
| `running scripts is disabled on this system` | Use `powershell -ExecutionPolicy Bypass -File scripts\<name>.ps1` as shown above. |
| `pip` fails with *No such file or directory* inside `.venv` | The folder path is too long. Move the project to `C:\AIML-66` and run setup again, or install into your global Python: `python -m pip install -r backend\requirements.txt`. |
| `Address already in use` / port 8000 busy | `scripts\start_backend.ps1 -Port 8010`, then open <http://127.0.0.1:8010>. |
| `ModuleNotFoundError: No module named 'app'` | Run commands from the repository root; use `--app-dir backend` for uvicorn. |
| Dashboard shows *API offline* | The backend is not running, or it is on another port. |
| Sign-in says *too many failed attempts* | Wait 5 minutes (protection against password guessing), or restart the server. |
| Pages look outdated after an update | Press Ctrl+F5 to reload without the browser cache. |
| Want a clean demo | Stop the server, run `scripts\start_backend.ps1 -Fresh`, then seed again. |

---

## Repository map

```text
backend/app/
  agents/          BaseAgent, Planner, Researcher, Executor, provider (simulated + LLM placeholder), behaviour profiles
  orchestration/   Orchestrator (state machine), TaskManager, run state, drift monitor, scenarios, services, runtime wiring
  events/          Event contract (Pydantic), EventBus, append-only hash-chained EventStore
  tools/           ToolRegistry (allowlist + risk), simulated tools, PermissionGateway, local knowledge base
  approvals/       HumanApprovalService (lifecycle, fail-closed expiry, replay-safe claim)
  termination/     TerminationController + counters
  audit/           AuditLogger, AuditVerifier (NT-3), TraceService
  evaluation/      MetricsService (live), KPI maths, oracle, harness (O5)
  persistence/     SQLite schema + access layer
  api/             REST routes and request schemas
  demo/            demo seeding
  main.py          FastAPI app factory (serves frontend/)
backend/tests/     100 automated tests
frontend/          Dashboard (index.html, styles.css, app.js)
configs/           default_config.json (validated limits and policies)
data/fixtures/     knowledge_base.json, eval_dev.json, eval_heldout.json
evaluation/        run_evaluation.py, results/ (JSON + CSV), reports/ (Markdown)
docs/              architecture, requirements, API, evaluation method, risks, limitations, viva questions, deliverables
scripts/           setup, start_backend, start_frontend, run_tests, seed_demo, run_evaluation (PowerShell)
PROJECT_STATUS.md  PRESENTATION_GUIDE.md  DEMO_SCRIPT.md
```

## Design

The interface was redesigned to remove the generic "AI-generated" look, following the audit-and-passes method of [unslop](https://github.com/heydamir/unslop) by Damir Sokolovsky (CC BY 4.0; method only, no code installed). The audit, direction and passes are recorded in [docs/DESIGN_AUDIT.md](docs/DESIGN_AUDIT.md).

## Requirements compliance

A requirement-by-requirement audit against the master prompt, with evidence, is in [docs/REQUIREMENTS_COMPLIANCE.md](docs/REQUIREMENTS_COMPLIANCE.md).

## Measured results (latest harness run)

Results from `evaluation/reports/latest.md`: 42 fixtures (21 dev + 21 held-out) × 5 repetitions, 210 runs per mode.

| KPI | O2 baseline | O3 candidate | Target |
|---|---|---|---|
| KPI-1 Task success rate | 73.8 % | 97.6 % | **PASS** |
| KPI-2 Termination reliability | 100 % | 100 % | **NOT MET** (ceiling: +3 pp impossible; no 20 % resource gain) |
| KPI-3 Intervention + audit completeness | 97.9 % (safety-critical 0 %) | 100 % (safety-critical 100 %) | **PASS** |
| KPI-4 Worst-condition retention | — | worst ratio 1.00 | **PASS** |
| KPI-5 ECE | N/A | N/A | **N/A** — the simulated provider gives no confidence output |
| KPI-6 Latency p95 | 13.7 ms | 13.8 ms (ratio 1.01) | **NOT MET** |

All five negative tests pass. AC-1, AC-3 and AC-4 pass. **AC-2 fails**: one held-out failure fixture (HO-F07) got a false-positive drift flag. This was not tuned away, because that would leak held-out data into development. See `docs/evaluation_methodology.md` and `docs/limitations.md`.
