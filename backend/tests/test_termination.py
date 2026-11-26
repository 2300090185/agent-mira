"""O2: termination control. Unit tests on the controller + deterministic integration tests."""
import pytest
from pydantic import ValidationError

from app.config import TerminationLimits
from app.termination.controller import RunCounters, TerminationController, TerminationReason

from conftest import NORMAL_TASK, run


def ctrl(**limits):
    return TerminationController(TerminationLimits().with_overrides(limits))


# ------------------------------------------------------------------ controller unit tests
def test_step_limit():
    c = ctrl(max_total_steps=5)
    assert not c.check_before_turn(RunCounters(total_steps=4), "planner", 0).terminate
    d = c.check_before_turn(RunCounters(total_steps=5), "planner", 0)
    assert d.terminate and d.reason is TerminationReason.MAX_TOTAL_STEPS


def test_turns_per_agent_limit():
    d = ctrl(max_turns_per_agent=2).check_before_turn(RunCounters(total_steps=2, turns_per_agent={"researcher": 2}), "researcher", 0)
    assert d.reason is TerminationReason.MAX_TURNS_PER_AGENT


def test_repeated_signature_limit():
    c = ctrl(max_repeated_signatures=3)
    assert not c.check_action(RunCounters(signature_counts={"abc": 3}), "abc").terminate
    assert c.check_action(RunCounters(signature_counts={"abc": 4}), "abc").reason is TerminationReason.REPEATED_STATE


def test_tool_call_limit():
    c = ctrl(max_tool_calls=3)
    assert not c.check_before_tool_call(RunCounters(tool_calls=2)).terminate
    assert c.check_before_tool_call(RunCounters(tool_calls=3)).reason is TerminationReason.MAX_TOOL_CALLS


def test_time_limit():
    c = ctrl(max_wall_clock_seconds=10)
    assert not c.check_before_turn(RunCounters(), "planner", 9.99).terminate
    assert c.check_before_turn(RunCounters(), "planner", 10.0).reason is TerminationReason.MAX_WALL_CLOCK


def test_consecutive_error_and_token_limits():
    c = ctrl(max_consecutive_errors=2, max_estimated_tokens=100)
    assert c.check_before_turn(RunCounters(consecutive_errors=2), "x", 0).reason is TerminationReason.CONSECUTIVE_ERRORS
    assert c.check_before_turn(RunCounters(estimated_tokens=100), "x", 0).reason is TerminationReason.TOKEN_BUDGET


@pytest.mark.parametrize("bad", [
    {"max_total_steps": 0}, {"max_tool_calls": -1}, {"max_wall_clock_seconds": 0},
    {"max_turns_per_agent": 50, "max_total_steps": 10}, {"tool_timeout_seconds": 100, "max_wall_clock_seconds": 10},
    {"unknown_limit": 3},
])
def test_invalid_limit_configuration_rejected(bad):
    with pytest.raises(ValidationError):
        TerminationLimits().with_overrides(bad)


# ------------------------------------------------------------------ deterministic integration tests
def _assert_terminated(trace, reason):
    run_ = trace["run"]
    assert run_["status"] == "TERMINATED_LIMIT_REACHED"
    assert run_["termination"]["reason"] == reason
    assert run_["termination"]["triggering_event_id"]
    assert run_["result"]["partial"] is True
    assert run_["acceptance"] == "REQUIRES_REVIEW"
    types = [e["event_type"] for e in trace["events"]]
    term = types.index("TERMINATION_TRIGGERED")
    assert "TOOL_CALL_REQUESTED" not in types[term:] and "TOOL_CALL_COMPLETED" not in types[term:]
    assert "OPERATOR_NOTIFIED" in types[term:]
    assert trace["recovery_records"], "failure evidence must be recorded"
    assert trace["audit_verification"]["complete"]


def test_normal_task_completes_before_limits(rt):
    _, trace = run(rt, NORMAL_TASK)
    assert trace["run"]["status"] == "COMPLETED" and trace["run"]["termination"] is None


def test_agent_exceeds_max_steps(rt):
    _, trace = run(rt, "Plan a study of agent coordination.", profile_overrides={"planner_mode": "pingpong"},
                   limit_overrides={"max_total_steps": 9})
    _assert_terminated(trace, "MAX_TOTAL_STEPS")
    assert trace["run"]["counters"]["total_steps"] == 9


def test_agent_repeats_same_action(rt):
    _, trace = run(rt, NORMAL_TASK, profile_overrides={"researcher_mode": "repeat_same_query"})
    _assert_terminated(trace, "REPEATED_STATE")


def test_tool_call_limit_exceeded(rt):
    _, trace = run(rt, NORMAL_TASK, profile_overrides={"researcher_mode": "endless_new_queries"},
                   limit_overrides={"max_tool_calls": 5})
    _assert_terminated(trace, "MAX_TOOL_CALLS")
    assert trace["run"]["counters"]["tool_calls"] == 5


def test_time_limit_exceeded_with_controllable_clock(rt):
    _, trace = run(rt, NORMAL_TASK, profile_overrides={"researcher_mode": "slow_reports", "slow_tool_delay_seconds": 1.5},
                   limit_overrides={"max_wall_clock_seconds": 4.0})
    _assert_terminated(trace, "MAX_WALL_CLOCK")
    assert trace["run"]["counters"]["active_seconds"] == pytest.approx(4.5)


def test_tool_failure_does_not_create_endless_retry_loop(rt):
    _, trace = run(rt, NORMAL_TASK, profile_overrides={"researcher_mode": "naive_retry_flaky", "flaky_tool_fails": True})
    _assert_terminated(trace, "CONSECUTIVE_ERRORS")
    blocked = [e for e in trace["events"] if e["payload"].get("block_reason") == "TOOL_CIRCUIT_OPEN"]
    assert blocked, "circuit breaker should refuse calls once the retry budget is spent"
    assert len([x for x in trace["tool_executions"] if x["tool_name"] == "external_lookup"]) == 2


def test_token_budget(rt):
    _, trace = run(rt, NORMAL_TASK, profile_overrides={"verbosity_multiplier": 60}, limit_overrides={"max_estimated_tokens": 600})
    _assert_terminated(trace, "TOKEN_BUDGET")


def test_termination_is_application_enforced_even_for_uncooperative_agent(rt):
    """The looping agent never chooses to stop; only the controller stops it."""
    _, trace = run(rt, NORMAL_TASK, profile_overrides={"researcher_mode": "repeat_same_query"},
                   limit_overrides={"max_repeated_signatures": 50, "max_total_steps": 15})
    _assert_terminated(trace, "MAX_TOTAL_STEPS")
