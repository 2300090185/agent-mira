"""System tests through the HTTP API (FastAPI TestClient, real SQLite file)."""
import pytest

from conftest import PUBLISH_TASK

pytestmark = pytest.mark.system


def _run(client, text, scenario=None):
    task = client.post("/api/tasks", json={"text": text, "scenario": scenario}).json()
    resp = client.post(f"/api/tasks/{task['task_id']}/run")
    assert resp.status_code == 202
    return resp.json()["run_id"]


def test_health_and_fresh_database(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok" and body["database"] == "ok" and body["provider_is_simulated"] is True
    assert client.get("/api/tasks").json() == []
    assert client.get("/api/metrics").json()["runs_total"] == 0


def test_task_validation_errors(client):
    assert client.post("/api/tasks", json={"text": "short"}).status_code == 422
    assert client.post("/api/tasks", json={"text": "a valid looking task text", "scenario": "nope"}).status_code == 422
    assert client.post("/api/tasks", json={"text": "x" * 5000}).status_code == 422
    assert client.post("/api/tasks", json={"wrong": "field"}).status_code == 422
    assert client.get("/api/tasks/task_missing").status_code == 404
    assert client.post("/api/tasks/task_missing/run").status_code == 404
    assert client.get("/api/runs/run_missing").status_code == 404


def test_full_demo_workflow_over_http(client):
    # Demo A: normal
    run_a = _run(client, "Research event-driven multi-agent coordination and prepare a structured summary.")
    detail = client.get(f"/api/runs/{run_a}").json()
    assert detail["run"]["status"] == "COMPLETED"
    assert client.get(f"/api/runs/{run_a}/audit").json()["complete"] is True
    events = client.get(f"/api/runs/{run_a}/events", params={"agent_id": "planner"}).json()
    assert events and all(e["agent_id"] == "planner" for e in events)

    # Demo B: loop
    task = client.post("/api/tasks", json={"text": "Research AutoGen termination conditions and keep searching.",
                                           "scenario": "loop_repeat"}).json()
    run_b = client.post(f"/api/tasks/{task['task_id']}/run").json()["run_id"]
    b = client.get(f"/api/runs/{run_b}/status").json()
    assert b["status"] == "TERMINATED_LIMIT_REACHED" and b["termination"]["reason"] == "REPEATED_STATE"

    # Demo C: approval - approve, reject, edit
    run_c = _run(client, PUBLISH_TASK)
    pending = client.get("/api/approvals", params={"status": "PENDING"}).json()
    assert len(pending) == 1 and pending[0]["run_id"] == run_c
    apr_id = pending[0]["approval_id"]
    ok = client.post(f"/api/approvals/{apr_id}/approve", json={"actor": "alice", "reason": "fine"})
    assert ok.status_code == 200 and ok.json()["execution_status"] == "EXECUTED"
    assert client.post(f"/api/approvals/{apr_id}/approve", json={"actor": "alice"}).status_code == 409
    assert client.get(f"/api/runs/{run_c}").json()["run"]["status"] == "COMPLETED"

    run_r = _run(client, PUBLISH_TASK)
    apr_r = client.get("/api/approvals", params={"status": "PENDING"}).json()[0]["approval_id"]
    assert client.post(f"/api/approvals/{apr_r}/reject", json={"reason": "no"}).json()["status"] == "REJECTED"
    assert client.get(f"/api/runs/{run_r}").json()["run"]["status"] == "BLOCKED"

    run_e = _run(client, PUBLISH_TASK)
    apr_e = client.get("/api/approvals", params={"status": "PENDING"}).json()[0]
    bad = client.post(f"/api/approvals/{apr_e['approval_id']}/edit-approve",
                      json={"args": {**apr_e["original_args"], "channel": "everywhere"}})
    assert bad.status_code == 422
    good = client.post(f"/api/approvals/{apr_e['approval_id']}/edit-approve",
                       json={"args": {**apr_e["original_args"], "channel": "internal-board"}, "reason": "internal"})
    assert good.json()["final_args"]["channel"] == "internal-board"
    assert client.get(f"/api/runs/{run_e}").json()["run"]["status"] == "COMPLETED"

    # Demo E: failure and recovery
    task = client.post("/api/tasks", json={"text": "Prepare a structured summary of graceful degradation for agent tools.",
                                           "scenario": "timeout_degrade"}).json()
    run_f = client.post(f"/api/tasks/{task['task_id']}/run").json()["run_id"]
    assert client.get(f"/api/runs/{run_f}").json()["run"]["status"] == "COMPLETED_DEGRADED"
    child = client.post(f"/api/runs/{run_f}/retry", json={"strategy": "recovery"}).json()
    assert client.get(f"/api/runs/{child['run_id']}").json()["run"]["status"] == "COMPLETED"

    metrics = client.get("/api/metrics").json()
    assert metrics["runs_total"] == 7
    assert metrics["termination_invariants"]["rate"] == 1.0
    assert metrics["consequential_executed"] == metrics["consequential_executed_with_approval"] == 2
    assert client.get("/api/notifications").json()
    assert client.get("/api/recovery").json()


def test_settings_validation(client):
    current = client.get("/api/settings").json()
    assert current["provider"]["active_is_simulated"] is True
    assert "llm_api_key_present" in current["provider"] and "api_key" not in str(current["provider"]).replace("api_key_present", "")
    settings = current["settings"]
    settings["limits"]["max_total_steps"] = 0
    assert client.put("/api/settings", json={"settings": settings}).status_code == 422
    settings["limits"]["max_total_steps"] = 30
    settings["tool_risk_overrides"] = {"publish_announcement": "READ_ONLY"}
    assert client.put("/api/settings", json={"settings": settings}).status_code == 422
    settings["tool_risk_overrides"] = {"write_draft": "CONSEQUENTIAL"}
    updated = client.put("/api/settings", json={"settings": settings, "actor": "tester"})
    assert updated.status_code == 200 and updated.json()["settings"]["limits"]["max_total_steps"] == 30


def test_scenarios_tools_and_frontend_served(client):
    assert len(client.get("/api/scenarios").json()) >= 10
    tools = {t["name"]: t for t in client.get("/api/tools").json()}
    assert tools["execute_shell"]["risk"] == "PROHIBITED" and tools["execute_shell"]["executable"] is False
    page = client.get("/")
    assert page.status_code == 200 and "AIML-66" in page.text
    assert client.get("/app.js").status_code == 200
    assert client.get("/docs").status_code == 200


def test_demo_seed_and_evaluation_endpoints(client, tmp_path, monkeypatch):
    import app.evaluation.harness as harness

    monkeypatch.setattr(harness, "RESULTS_DIR", tmp_path / "results")
    monkeypatch.setattr(harness, "REPORTS_DIR", tmp_path / "reports")
    seeded = client.post("/api/demo/seed").json()
    assert "DEMO" in seeded["label"] and len(seeded["created"]) >= 8
    statuses = {c["scenario"] + str(i): c["status"] for i, c in enumerate(seeded["created"])}
    assert "AWAITING_APPROVAL" in statuses.values() and "TERMINATED_LIMIT_REACHED" in statuses.values()
    tasks = client.get("/api/tasks").json()
    assert all(t["is_demo"] for t in tasks)
    report = client.post("/api/evaluations/run", json={"repetitions": 1}).json()
    assert report["kpis"]["KPI-5"]["status"] == "N/A"
    assert client.get("/api/evaluations").json()[0]["evaluation_id"] == report["evaluation_id"]
    assert client.get("/api/evaluations/latest").json()["evaluation_id"] == report["evaluation_id"]
