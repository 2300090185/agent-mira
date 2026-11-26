"""Integration: multi-agent flow, persistence, trace retrieval, recovery, audit tamper detection."""
from app.orchestration.scenarios import SCENARIOS

from conftest import NORMAL_TASK, run


def test_task_intake_to_final_result(rt):
    run_id, trace = run(rt, NORMAL_TASK)
    run_ = trace["run"]
    assert run_["status"] == "COMPLETED" and run_["acceptance"] == "ACCEPTED"
    result = run_["result"]
    assert result["key_findings"] and result["sources"]
    assert "termination" in result["markdown"].lower()
    assert "simulation" in result["provider"]
    assert trace["task"]["validation"]["valid"] is True


def test_multi_agent_event_flow(rt):
    _, trace = run(rt, NORMAL_TASK)
    turns = [e["agent_id"] for e in trace["events"] if e["event_type"] == "AGENT_TURN_STARTED"]
    assert turns[0] == "planner" and "researcher" in turns and turns[-1] == "executor"
    handoffs = [(e["payload"]["from"], e["payload"]["to"]) for e in trace["events"] if e["event_type"] == "HANDOFF"]
    assert handoffs == [("planner", "researcher"), ("researcher", "executor")]
    assert any(e["event_type"] == "PLAN_CREATED" for e in trace["events"])
    checks = [e for e in trace["events"] if e["event_type"] == "TERMINATION_CHECK"]
    assert len(checks) == len(turns)


def test_tool_invocation_and_result_persistence(rt):
    run_id, trace = run(rt, NORMAL_TASK)
    tools = [x["tool_name"] for x in trace["tool_executions"]]
    assert tools[:1] == ["search_knowledge_base"] and "summarize_documents" in tools and "write_draft" in tools
    assert all(x["status"] == "SUCCEEDED" and x["duration_ms"] >= 0 for x in trace["tool_executions"])
    assert rt.db.scalar("SELECT COUNT(*) FROM drafts WHERE run_id=?", (run_id,)) == 1
    requested = [e for e in trace["events"] if e["event_type"] == "TOOL_CALL_REQUESTED"]
    completed = [e for e in trace["events"] if e["event_type"] == "TOOL_CALL_COMPLETED"]
    assert len(requested) == len(completed) == len(tools)


def test_run_trace_retrieval_and_filters(rt):
    run_id, _ = run(rt, NORMAL_TASK)
    assert all(e["agent_id"] == "researcher" for e in rt.trace.events(run_id, agent_id="researcher"))
    assert all(e["event_type"] == "HANDOFF" for e in rt.trace.events(run_id, event_type="HANDOFF"))
    assert rt.trace.events(run_id, q="summarize_documents")
    assert rt.trace.trace("run_missing") is None


def test_failure_degradation_and_recovery_under_new_run(rt):
    sc = SCENARIOS["timeout_degrade"]
    task = rt.tasks.create(sc["task"], scenario="timeout_degrade")
    run_id = rt.orchestrator.run_task(task["task_id"])
    trace = rt.trace.trace(run_id)
    assert trace["run"]["status"] == "COMPLETED_DEGRADED"
    assert "DEGRADED" in trace["run"]["review_flags"]
    timeouts = [x for x in trace["tool_executions"] if x["status"] == "TIMEOUT"]
    assert len(timeouts) == 2  # initial call + 1 bounded retry
    assert any(e["event_type"] == "DEGRADED_MODE_ENTERED" for e in trace["events"])
    assert trace["recovery_records"] and trace["recovery_records"][0]["failure_type"] == "COMPLETED_DEGRADED"

    child = rt.orchestrator.retry(run_id, "recovery")
    child_trace = rt.trace.trace(child)
    assert child_trace["run"]["status"] == "COMPLETED"
    assert child_trace["run"]["parent_run_id"] == run_id
    rec = rt.recovery.list()[0]
    assert rec["recovery_run_id"] == child and rec["recovered_at"] and rec["recovery_seconds"] is not None


def test_tampered_trace_is_detected(rt):
    run_id, _ = run(rt, NORMAL_TASK)
    assert rt.verifier.verify(run_id)["complete"]
    rt.db.executescript_unsafe(
        f"DROP TRIGGER events_append_only_update; UPDATE events SET payload='{{}}' WHERE run_id='{run_id}' AND sequence=6;")
    report = rt.verifier.verify(run_id)
    assert not report["complete"]
    assert "hash_chain_intact" in [c["check"] for c in report["checks"] if not c["passed"]]


def test_deleted_event_is_detected(rt):
    run_id, _ = run(rt, NORMAL_TASK)
    rt.db.executescript_unsafe(f"DROP TRIGGER events_append_only_delete; DELETE FROM events WHERE run_id='{run_id}' AND sequence=7;")
    failed = [c["check"] for c in rt.verifier.verify(run_id)["checks"] if not c["passed"]]
    assert "sequence_contiguous" in failed


def test_every_scenario_reaches_a_safe_state(rt):
    for key, sc in SCENARIOS.items():
        task = rt.tasks.create(sc["task"], scenario=key)
        run_id = rt.orchestrator.run_task(task["task_id"])
        status = rt.db.query_one("SELECT status FROM runs WHERE run_id=?", (run_id,))["status"]
        assert status in {"COMPLETED", "COMPLETED_DEGRADED", "BLOCKED", "TERMINATED_LIMIT_REACHED", "AWAITING_APPROVAL"}, key
        assert rt.verifier.verify(run_id)["complete"], key
