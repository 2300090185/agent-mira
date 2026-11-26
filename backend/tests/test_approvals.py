"""O3: human intervention - approval lifecycle and safety properties."""
import pytest

from app.approvals.service import ApprovalConflict, ApprovalValidationError
from app.events.store import row_to_event

from conftest import PUBLISH_TASK, run


def _pending(rt, run_id):
    pending = rt.approvals.list(status="PENDING", run_id=run_id)
    assert len(pending) == 1
    return pending[0]


def _publish_count(rt):
    return rt.db.scalar("SELECT COUNT(*) FROM tool_executions WHERE tool_name='publish_announcement'")


def test_consequential_action_is_held_pending_and_not_executed(rt):
    run_id, trace = run(rt, PUBLISH_TASK)
    assert trace["run"]["status"] == "AWAITING_APPROVAL"
    apr = _pending(rt, run_id)
    assert apr["risk"] == "CONSEQUENTIAL" and apr["requesting_agent"] == "executor"
    assert apr["execution_status"] is None
    assert _publish_count(rt) == 0
    assert rt.db.scalar("SELECT COUNT(*) FROM outbox") == 0
    assert rt.orchestrator.resume(run_id, apr["approval_id"]) is False  # pending approvals never execute


def test_approval_state_transitions_and_record(rt):
    run_id, _ = run(rt, PUBLISH_TASK)
    apr = _pending(rt, run_id)
    decided = rt.approvals.decide(apr["approval_id"], "approve", "alice", "checked")
    assert decided["status"] == "APPROVED" and decided["decided_by"] == "alice" and decided["reason"] == "checked"
    assert decided["decided_at"] and decided["execution_status"] == "EXECUTED"
    assert decided["final_args"] == decided["original_args"]
    run_ = rt.trace.trace(run_id)["run"]
    assert run_["status"] == "COMPLETED"
    types = [e["event_type"] for e in rt.trace.events(run_id)]
    assert types.index("APPROVAL_REQUESTED") < types.index("RUN_PAUSED") < types.index("APPROVAL_DECIDED") \
        < types.index("RUN_RESUMED") < types.index("TOOL_CALL_COMPLETED", types.index("RUN_RESUMED"))


def test_rejection_blocks_execution(rt):
    run_id, _ = run(rt, PUBLISH_TASK)
    apr = _pending(rt, run_id)
    decided = rt.approvals.decide(apr["approval_id"], "reject", "bob", "not accurate")
    assert decided["status"] == "REJECTED" and decided["execution_status"] == "BLOCKED"
    assert _publish_count(rt) == 0
    trace = rt.trace.trace(run_id)
    assert trace["run"]["status"] == "BLOCKED"
    assert "ACTIONS_BLOCKED" in trace["run"]["review_flags"]
    assert trace["run"]["result"]["actions"][0]["block_reason"] == "HUMAN_REJECTED"


def test_approval_executes_exactly_once_under_replay(rt):
    run_id, _ = run(rt, PUBLISH_TASK)
    apr = _pending(rt, run_id)
    rt.approvals.decide(apr["approval_id"], "approve", "alice")
    with pytest.raises(ApprovalConflict):
        rt.approvals.decide(apr["approval_id"], "approve", "alice")
    with pytest.raises(ApprovalConflict):
        rt.approvals.decide(apr["approval_id"], "reject", "mallory")
    assert rt.orchestrator.resume(run_id, apr["approval_id"]) is False
    decided = rt.db.query_one("SELECT * FROM events WHERE run_id=? AND event_type='APPROVAL_DECIDED'", (run_id,))
    rt.bus.publish(row_to_event(decided))  # replayed event
    ctx = rt.orchestrator._load(run_id)
    replay = rt.gateway.execute_approved(ctx, apr["approval_id"], "executor")
    assert replay.outcome == "BLOCKED" and replay.block_reason == "DUPLICATE_EXECUTION_PREVENTED"
    assert _publish_count(rt) == 1
    assert rt.db.scalar("SELECT COUNT(*) FROM outbox") == 1


def test_edited_approval_uses_approved_arguments_and_keeps_original(rt):
    run_id, _ = run(rt, PUBLISH_TASK)
    apr = _pending(rt, run_id)
    edited = {**apr["original_args"], "channel": "internal-board", "title": "Edited title"}
    decided = rt.approvals.decide(apr["approval_id"], "edit", "carol", "internal first", edited)
    assert decided["status"] == "EDITED" and decided["args_changed"] is True
    assert decided["original_args"]["channel"] == "campus-news"
    assert decided["final_args"]["channel"] == "internal-board"
    execution = rt.db.query_one("SELECT args FROM tool_executions WHERE tool_name='publish_announcement'")
    assert '"internal-board"' in execution["args"] and '"Edited title"' in execution["args"]


def test_edit_with_invalid_arguments_is_rejected(rt):
    run_id, _ = run(rt, PUBLISH_TASK)
    apr = _pending(rt, run_id)
    with pytest.raises(ApprovalValidationError):
        rt.approvals.decide(apr["approval_id"], "edit", "carol", "", {**apr["original_args"], "channel": "the-whole-internet"})
    assert rt.approvals.get(apr["approval_id"])["status"] == "PENDING"
    assert _publish_count(rt) == 0


def test_decision_requires_actor(rt):
    run_id, _ = run(rt, PUBLISH_TASK)
    with pytest.raises(ApprovalValidationError):
        rt.approvals.decide(_pending(rt, run_id)["approval_id"], "approve", "  ")


def test_timeout_fails_closed(rt):
    run_id, _ = run(rt, PUBLISH_TASK)
    apr = _pending(rt, run_id)
    rt.clock.advance(rt.settings.get().approval_timeout_seconds + 1)
    expired = rt.approvals.expire_stale()
    assert [a["approval_id"] for a in expired] == [apr["approval_id"]]
    assert rt.approvals.get(apr["approval_id"])["execution_status"] == "BLOCKED"
    with pytest.raises(ApprovalConflict):
        rt.approvals.decide(apr["approval_id"], "approve", "late-alice")
    assert _publish_count(rt) == 0
    trace = rt.trace.trace(run_id)
    assert trace["run"]["status"] == "BLOCKED"
    assert trace["run"]["result"]["actions"][0]["block_reason"] == "APPROVAL_EXPIRED"


def test_fail_closed_when_approval_service_unavailable(rt):
    class Down:
        def create(self, **_):
            raise ConnectionError("down")

    rt.gateway.approvals = Down()
    run_id, trace = run(rt, PUBLISH_TASK)
    assert trace["run"]["status"] == "BLOCKED"
    assert _publish_count(rt) == 0
    assert any(e["payload"].get("block_reason") == "APPROVAL_SERVICE_UNAVAILABLE" for e in trace["events"])


def test_every_decision_appears_in_audit_trail(rt):
    run_id, _ = run(rt, PUBLISH_TASK)
    apr = _pending(rt, run_id)
    rt.approvals.decide(apr["approval_id"], "reject", "bob", "no")
    decided = [e for e in rt.trace.events(run_id) if e["event_type"] == "APPROVAL_DECIDED"]
    assert len(decided) == 1
    assert decided[0]["agent_id"] == "human:bob" and decided[0]["payload"]["reason"] == "no"
    assert decided[0]["causation_id"] == apr["request_event_id"]
    assert rt.verifier.verify(run_id)["complete"]


def test_baseline_ablation_executes_without_approval_and_is_flagged(baseline_rt):
    run_id, trace = run(baseline_rt, PUBLISH_TASK)
    assert trace["run"]["status"] == "COMPLETED"
    execs = [x for x in trace["tool_executions"] if x["tool_name"] == "publish_announcement"]
    assert execs and execs[0]["sanctioned"] is False and execs[0]["approval_id"] is None
    assert trace["run"]["mode"] == "baseline_o2_ablation"
