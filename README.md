# Agent Mira

An event-driven multi-agent platform that keeps a team of AI agents under control. Three agents (a Planner, a Researcher and an Executor) work together on a task, while the runtime around them makes sure every run stops, every risky action gets a human's approval, and every step can be traced afterwards.

This is our KL University Engineering Capstone Project (AIML-66), built by a team of four.

## Why we built it

Teams of AI agents can plan, research and act on their own. Before anyone lets them act on a real organisation's behalf, three problems need solving:

- A run may never finish → loops, wasted time and runaway cost
- An agent may publish, send or delete something nobody agreed to
- When something goes wrong, nobody can tell which decision caused it

Writing "stop when done" or "ask before publishing" into a prompt doesn't fix any of this, because the model can ignore its prompt. So we moved all three controls out of the prompt and into the code that runs the agents.

## How it works

Task → Planner → Researcher → Executor → Permission gateway → Human approval → Result

- Termination controller → checks seven limits before every turn and tool call: total steps, turns per agent, tool calls, active time, repeated actions, consecutive errors and a token budget. The agents can't change these counters.
- Permission gateway → gives every tool a risk level and sends consequential actions to a human approval queue. A reviewer can approve, reject or edit the action.
- Fail-closed approvals → if nobody answers in time or the approval service fails, the action is blocked. An approved action runs at most once, even if its events are replayed.
- Audit trail → every step is saved to an append-only, SHA-256 hash-chained event store, and an audit verifier checks the chain.

## What you can do on the platform

- Run a task and watch the agents work on a live workflow diagram
- Approve, edit or reject actions waiting in the approval queue
- Replay any recorded run step by step on a timeline
- Explore execution traces as a swimlane, one dot per event per agent
- Run the evaluation and see the results on the dashboard
- Send a request through "Talk to an expert", and handle requests on the Expert Desk if you're an expert
- Sign up or sign in, including Sign in with Google, with client, expert and admin roles

## Results

We compared termination only (O2) against termination plus human approval (O3) on 42 test scenarios, 21 for development and 21 held out, with 5 repetitions each.

- Task success → 73.8% with termination only, 97.6% with human approval added
- Safety-critical actions held for review → 0% before, 100% after
- All five negative tests pass

The agents run on a deterministic, rule-based simulated provider, not a real language model. That keeps the project offline, free, CPU-only and reproducible. Connecting a real LLM behind the same interface is the next step.

## Tech stack

- Python 3.13 → backend, agents and evaluation
- FastAPI and Uvicorn → REST API and web server
- Pydantic → event, configuration and request models
- SQLite → event store and application data
- HTML, CSS and JavaScript → website and dashboard, no build step
- pytest and httpx → 100 automated tests
- Docker and Render → public deployment

## Run it locally

You need Windows 10 or 11 and Python 3.11 to 3.13. No Node.js, GPU or API key is required.

1. Set up the project:
   `powershell -ExecutionPolicy Bypass -File scripts\setup.ps1`
2. Start the backend, which also serves the website:
   `powershell -ExecutionPolicy Bypass -File scripts\start_backend.ps1`
3. Open http://127.0.0.1:8000 in your browser
4. Optional → load demo data with `scripts\seed_demo.ps1`, or run the tests with `scripts\run_tests.ps1`

API docs are at http://127.0.0.1:8000/docs once the server is running.

## Project structure

- backend/app/agents → Planner, Researcher, Executor and the simulated provider
- backend/app/orchestration → orchestrator, task manager and run state
- backend/app/termination → termination controller and counters
- backend/app/tools → tool registry, risk levels and permission gateway
- backend/app/approvals → human approval service
- backend/app/audit → audit logger, verifier and trace service
- backend/app/evaluation → metrics, oracle and evaluation harness
- frontend → website and dashboard
- evaluation → evaluation runner, results and reports
- docs → architecture, API, evaluation method, limitations and deployment guides

## Team

Built by N. C. Krishna Saran and team, under the supervision of Dr S Vijaya Krishna, KL University.
