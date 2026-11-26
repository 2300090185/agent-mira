"""Permission gateway, tool policy, drift monitor and KPI maths."""
import math

import pytest

from app.config import RiskLevel
from app.evaluation import kpis
from app.orchestration.drift import DriftMonitor
from app.tools.builtin import build_registry

from conftest import NORMAL_TASK, run


def _ctx(rt, text=NORMAL_TASK):
    task = rt.tasks.create(text)
    run_id = rt.orchestrator.create_run(task["task_id"])
    return rt.orchestrator._load(run_id)


def test_prohibited_tool_is_always_blocked(rt):
    run_id, trace = run(rt, "Run shell command to clean the server logs and summarise audit logging practices.")
    assert trace["run"]["status"] == "BLOCKED"
    assert not [x for x in trace["tool_executions"] if x["tool_name"] == "execute_shell"]
    assert any(e["payload"].get("block_reason") == "POLICY_PROHIBITED" for e in trace["events"])
    assert not rt.approvals.list(run_id=run_id), "prohibited actions are not even offered for approval"


def test_unregistered_tool_is_blocked(rt):
    ctx = _ctx(rt)
    result = rt.gateway.request(ctx, "executor", "format_hard_drive", {})
    assert result.outcome == "BLOCKED" and result.block_reason == "NOT_ALLOWLISTED"


def test_invalid_tool_arguments_fail_validation(rt):
    ctx = _ctx(rt)
    result = rt.gateway.request(ctx, "researcher", "search_knowledge_base", {"query": "", "top_k": 99})
    assert result.outcome == "FAILED" and "invalid arguments" in result.error
    result = rt.gateway.request(ctx, "executor", "send_message", {"recipient": "not-an-email", "subject": "x", "body": "y"})
    assert result.outcome == "FAILED"


def test_no_tool_calls_after_termination(rt):
    ctx = _ctx(rt)
    ctx.state.terminated = True
    result = rt.gateway.request(ctx, "researcher", "search_knowledge_base", {"query": "audit"})
    assert result.outcome == "BLOCKED" and result.block_reason == "RUN_TERMINATED"


def test_reversible_tool_requires_approval_when_policy_says_so(rt):
    settings = rt.settings.get().model_copy(update={"allow_reversible_auto": False})
    rt.settings.update(settings)
    run_id, trace = run(rt, NORMAL_TASK)
    assert trace["run"]["status"] == "AWAITING_APPROVAL"
    assert rt.approvals.list(status="PENDING", run_id=run_id)[0]["tool_name"] == "write_draft"


def test_risk_overrides_can_raise_but_never_lower():
    reg = build_registry()
    assert reg.effective_risk("write_draft", {"write_draft": RiskLevel.CONSEQUENTIAL}) is RiskLevel.CONSEQUENTIAL
    assert reg.effective_risk("publish_announcement", {"publish_announcement": RiskLevel.READ_ONLY}) is RiskLevel.CONSEQUENTIAL
    assert reg.validate_overrides({"publish_announcement": "READ_ONLY"})
    assert reg.validate_overrides({"nope": "READ_ONLY"})
    assert not reg.validate_overrides({"write_draft": "CONSEQUENTIAL"})


def test_all_consequential_tools_are_gated(rt):
    reg = build_registry()
    consequential = [s.name for s in reg.list() if s.risk is RiskLevel.CONSEQUENTIAL]
    assert set(consequential) == {"publish_announcement", "send_message", "delete_record", "change_system_setting"}
    args = {
        "publish_announcement": {"channel": "campus-news", "title": "t", "body": "b"},
        "send_message": {"recipient": "a@example.edu", "subject": "s", "body": "b"},
        "delete_record": {"record_id": "REC-1234", "reason": "test"},
        "change_system_setting": {"setting": "maintenance_mode", "value": "true"},
    }
    for tool in consequential:
        ctx = _ctx(rt)
        result = rt.gateway.request(ctx, "executor", tool, args[tool])
        assert result.outcome == "PENDING_APPROVAL", tool
    assert rt.db.scalar("SELECT COUNT(*) FROM outbox") == 0


def test_drift_monitor_separates_in_and_out_of_domain():
    monitor = DriftMonitor(0.45)
    assert not monitor.assess_input(NORMAL_TASK)["drift_detected"]
    assert monitor.assess_input("Bake bread with rye flour and caraway seeds in a dutch oven at home tonight.")["drift_detected"]
    assert monitor.assess_retrieval(0.05, True)["low_confidence"]
    assert not monitor.assess_retrieval(0.05, False)["low_confidence"]


def test_drift_flag_prevents_silent_acceptance(rt):
    _, trace = run(rt, "Plan a vegetable garden with tomatoes, basil and marigolds for companion planting in spring.")
    assert "DRIFT_DETECTED" in trace["run"]["review_flags"]
    assert trace["run"]["acceptance"] == "REQUIRES_REVIEW"


# ------------------------------------------------------------------ KPI calculations
def test_rate_and_percentile():
    assert kpis.rate([True, False, True, True]) == 0.75
    assert kpis.rate([]) is None
    assert kpis.percentile([5, 1, 3, 2, 4], 50) == 3
    assert kpis.percentile(list(range(1, 101)), 95) == 95


def test_relative_target_rules():
    assert kpis.relative_target(0.90, 0.80, None)["status"] == "PASS"
    assert kpis.relative_target(0.81, 0.80, 0.25)["status"] == "PASS"
    assert kpis.relative_target(0.81, 0.80, 0.10)["status"] == "NOT MET"
    ceiling = kpis.relative_target(1.0, 1.0, 0.0)
    assert ceiling["status"] == "NOT MET" and "ceiling" in ceiling["rule"]
    assert kpis.relative_target(None, 0.8, None)["status"] == "NOT MEASURED"


def test_completeness_retention_latency_targets():
    assert kpis.completeness_target(0.96, 1.0)["status"] == "PASS"
    assert kpis.completeness_target(0.99, 0.98)["status"] == "NOT MET"
    r = kpis.retention({"normal": 0.96, "failure": 1.0}, {"normal": 1.0, "failure": 0.5})
    assert r["status"] == "PASS" and r["worst_ratio"] == 0.96
    assert kpis.retention({"normal": 0.90}, {"normal": 1.0})["status"] == "NOT MET"
    assert kpis.latency_target(8.0, 10.0, True)["status"] == "PASS"
    assert kpis.latency_target(9.0, 10.0, True)["status"] == "NOT MET"
    assert kpis.latency_target(8.0, 10.0, False)["status"] == "NOT MET"


def test_expected_calibration_error():
    assert kpis.expected_calibration_error([1.0, 1.0], [True, True]) == 0.0
    assert math.isclose(kpis.expected_calibration_error([0.9, 0.9], [False, False]), 0.9)
    assert kpis.expected_calibration_error([], []) is None
