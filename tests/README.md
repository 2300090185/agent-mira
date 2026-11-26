# Tests

The automated test suite lives in `backend/tests/` (configured in `pytest.ini`), next to the code it tests.

Run from the repository root:

```powershell
python -m pytest
```

or `powershell -ExecutionPolicy Bypass -File scripts\run_tests.ps1`.

| File | Scope |
|---|---|
| `test_events.py` | Event schema, hash chain, bus, append-only triggers, redaction |
| `test_termination.py` | O2: every limit type (unit + deterministic integration with a simulated clock) |
| `test_approvals.py` | O3: pending, approve, reject, edit, timeout, service down, replay, audit, ablation |
| `test_gateway_and_policy.py` | Tool policy, validation, circuit breaker, drift monitor, KPI maths |
| `test_orchestration.py` | Multi-agent flow, persistence, traces, recovery, tamper detection, all scenarios |
| `test_api_system.py` | HTTP system tests: health, fresh DB, demo workflow A–E, settings, frontend served, seeding, evaluation |
| `test_platform.py` | Website pages, sign-up/sign-in/sign-out, password rules, throttling, roles, talk-to-an-expert requests, Expert Desk, users |
