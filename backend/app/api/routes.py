"""REST endpoints. See docs/api.md and /docs (Swagger UI)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from app.agents.provider import provider_status
from app.api.deps import require_role
from app.api.schemas import (
    DecisionRequest,
    EditApproveRequest,
    EvaluationRequest,
    RetryRequest,
    RunRequest,
    SettingsUpdate,
    TaskCreate,
)
from app.audit.trace import decode_run
from app.core.util import loads
from app.orchestration.runtime import Runtime
from app.orchestration.scenarios import list_scenarios

router = APIRouter(prefix="/api")


def rt(request: Request) -> Runtime:
    return request.app.state.runtime


def _not_found(what: str, ident: str) -> HTTPException:
    return HTTPException(status_code=404, detail=f"{what} {ident} not found")


# ---------------------------------------------------------------------- health / meta
@router.get("/scenarios", tags=["meta"])
def scenarios() -> list[dict[str, Any]]:
    return list_scenarios()


@router.get("/tools", tags=["meta"])
def tools(request: Request) -> list[dict[str, Any]]:
    runtime = rt(request)
    overrides = runtime.settings.get().tool_risk_overrides
    return [{**spec.describe(), "effective_risk": runtime.registry.effective_risk(spec.name, overrides).value}
            for spec in runtime.registry.list()]


@router.get("/notifications", tags=["meta"])
def notifications(request: Request, limit: int = Query(30, ge=1, le=200)) -> list[dict[str, Any]]:
    notes = rt(request).notifications.list(limit)
    user = getattr(request.state, "user", None)
    if user and user["role"] == "client":
        notes = [n for n in notes if n["kind"] != "CONSULTATION_REQUESTED"]
    return notes


# ---------------------------------------------------------------------- tasks
@router.post("/tasks", status_code=201, tags=["tasks"])
def create_task(body: TaskCreate, request: Request) -> dict[str, Any]:
    runtime = rt(request)
    user = getattr(request.state, "user", None)
    task = runtime.tasks.create(body.text, body.title, body.scenario, created_by=user["user_id"] if user else None)
    if body.run_immediately:
        run_id = runtime.orchestrator.run_task(task["task_id"])
        task = {**runtime.tasks.get(task["task_id"]), "started_run_id": run_id}
    return task


@router.get("/tasks", tags=["tasks"])
def list_tasks(request: Request, limit: int = Query(200, ge=1, le=1000)) -> list[dict[str, Any]]:
    return rt(request).tasks.list(limit)


@router.get("/tasks/{task_id}", tags=["tasks"])
def get_task(task_id: str, request: Request) -> dict[str, Any]:
    task = rt(request).tasks.get(task_id)
    if task is None:
        raise _not_found("task", task_id)
    return task


@router.post("/tasks/{task_id}/run", status_code=202, tags=["tasks"])
def run_task(task_id: str, request: Request, body: RunRequest | None = None) -> dict[str, Any]:
    runtime = rt(request)
    if runtime.tasks.get(task_id) is None:
        raise _not_found("task", task_id)
    run_id = runtime.orchestrator.run_task(task_id, scenario=body.scenario if body else None)
    row = runtime.db.query_one("SELECT run_id, status FROM runs WHERE run_id=?", (run_id,))
    return {"run_id": run_id, "task_id": task_id, "status": row["status"]}


# ---------------------------------------------------------------------- runs
@router.get("/runs", tags=["runs"])
def list_runs(request: Request, status: str | None = None, task_id: str | None = None,
              limit: int = Query(200, ge=1, le=1000)) -> list[dict[str, Any]]:
    sql = ("SELECT r.run_id, r.task_id, r.parent_run_id, r.status, r.mode, r.scenario, r.acceptance, r.review_flags, "
           "r.termination, r.is_demo, r.created_at, r.ended_at, r.compute_ms, r.counters, t.title FROM runs r "
           "JOIN tasks t ON t.task_id=r.task_id WHERE 1=1")
    params: list[Any] = []
    if status:
        sql += " AND r.status=?"
        params.append(status)
    if task_id:
        sql += " AND r.task_id=?"
        params.append(task_id)
    sql += " ORDER BY r.created_at DESC LIMIT ?"
    params.append(limit)
    out = []
    for r in rt(request).db.query(sql, params):
        out.append({**r, "review_flags": loads(r["review_flags"], []), "termination": loads(r["termination"], None),
                    "counters": loads(r["counters"], {}), "is_demo": bool(r["is_demo"])})
    return out


@router.get("/runs/{run_id}", tags=["runs"])
def get_run(run_id: str, request: Request) -> dict[str, Any]:
    trace = rt(request).trace.trace(run_id)
    if trace is None:
        raise _not_found("run", run_id)
    return trace


@router.get("/runs/{run_id}/status", tags=["runs"])
def get_run_status(run_id: str, request: Request) -> dict[str, Any]:
    runtime = rt(request)
    run = decode_run(runtime.db.query_one("SELECT * FROM runs WHERE run_id=?", (run_id,)))
    if run is None:
        raise _not_found("run", run_id)
    last = runtime.db.query_one("SELECT sequence, event_type, agent_id FROM events WHERE run_id=? ORDER BY sequence DESC LIMIT 1", (run_id,))
    state = run["state"]
    return {"run_id": run_id, "status": run["status"], "counters": run["counters"],
            "limits": run["config_snapshot"].get("effective_limits"), "next_agent": state.get("next_agent"),
            "awaiting_approval_id": state.get("awaiting_approval_id"), "last_event": last,
            "termination": run["termination"], "review_flags": run["review_flags"]}


@router.get("/runs/{run_id}/events", tags=["runs"])
def get_run_events(run_id: str, request: Request, event_type: str | None = None, agent_id: str | None = None,
                   status: str | None = None, q: str | None = Query(None, max_length=200)) -> list[dict[str, Any]]:
    runtime = rt(request)
    if runtime.db.query_one("SELECT run_id FROM runs WHERE run_id=?", (run_id,)) is None:
        raise _not_found("run", run_id)
    return runtime.trace.events(run_id, event_type, agent_id, status, q)


@router.get("/runs/{run_id}/audit", tags=["runs"])
def verify_run(run_id: str, request: Request) -> dict[str, Any]:
    runtime = rt(request)
    if runtime.db.query_one("SELECT run_id FROM runs WHERE run_id=?", (run_id,)) is None:
        raise _not_found("run", run_id)
    return runtime.verifier.verify(run_id)


@router.post("/runs/{run_id}/retry", status_code=202, tags=["runs"])
def retry_run(run_id: str, request: Request, body: RetryRequest | None = None) -> dict[str, Any]:
    runtime = rt(request)
    child = runtime.orchestrator.retry(run_id, (body or RetryRequest()).strategy)
    row = runtime.db.query_one("SELECT status FROM runs WHERE run_id=?", (child,))
    return {"run_id": child, "parent_run_id": run_id, "status": row["status"]}


# ---------------------------------------------------------------------- approvals
@router.get("/approvals", tags=["approvals"])
def list_approvals(request: Request, status: str | None = None, run_id: str | None = None) -> list[dict[str, Any]]:
    runtime = rt(request)
    runtime.approvals.expire_stale()
    return runtime.approvals.list(status, run_id)


@router.get("/approvals/{approval_id}", tags=["approvals"])
def get_approval(approval_id: str, request: Request) -> dict[str, Any]:
    return rt(request).approvals.get(approval_id)


def _actor(request: Request, body: DecisionRequest) -> str:
    """The decision-maker is the signed-in user (body.actor is ignored when signed in)."""
    user = getattr(request.state, "user", None)
    if user:
        return user["full_name"][:64]
    return (body.actor or rt(request).settings.get().operator_name).strip()


@router.post("/approvals/{approval_id}/approve", tags=["approvals"])
def approve(approval_id: str, body: DecisionRequest, request: Request) -> dict[str, Any]:
    return rt(request).approvals.decide(approval_id, "approve", _actor(request, body), body.reason)


@router.post("/approvals/{approval_id}/reject", tags=["approvals"])
def reject(approval_id: str, body: DecisionRequest, request: Request) -> dict[str, Any]:
    return rt(request).approvals.decide(approval_id, "reject", _actor(request, body), body.reason)


@router.post("/approvals/{approval_id}/edit-approve", tags=["approvals"])
def edit_approve(approval_id: str, body: EditApproveRequest, request: Request) -> dict[str, Any]:
    return rt(request).approvals.decide(approval_id, "edit", _actor(request, body), body.reason, body.args)


# ---------------------------------------------------------------------- metrics / evaluation
@router.get("/metrics", tags=["evaluation"])
def metrics(request: Request) -> dict[str, Any]:
    runtime = rt(request)
    runtime.approvals.expire_stale()
    return runtime.metrics.overview()


@router.get("/recovery", tags=["evaluation"])
def recovery(request: Request) -> list[dict[str, Any]]:
    return rt(request).recovery.list()


@router.get("/evaluations", tags=["evaluation"])
def list_evaluations(request: Request) -> list[dict[str, Any]]:
    rows = rt(request).db.query("SELECT * FROM evaluations ORDER BY created_at DESC LIMIT 20")
    return [{**r, "summary": loads(r["summary"], {})} for r in rows]


@router.get("/evaluations/latest", tags=["evaluation"])
def latest_evaluation(request: Request) -> Any:
    from app.evaluation.harness import load_latest_report

    runtime = rt(request)
    row = runtime.db.query_one("SELECT * FROM evaluations ORDER BY created_at DESC LIMIT 1")
    if row:
        report = load_latest_report(row["results_path"])
        if report:
            return report
    report = load_latest_report(None)
    if report:
        return report
    return JSONResponse(status_code=404, content={"detail": "no evaluation has been run yet (status: NOT MEASURED)"})


@router.post("/evaluations/run", tags=["evaluation"])
def run_evaluation_endpoint(request: Request, body: EvaluationRequest | None = None,
                            _: dict[str, Any] = Depends(require_role("expert", "admin"))) -> dict[str, Any]:
    from app.evaluation.harness import record_evaluation, run_evaluation

    runtime = rt(request)
    report = run_evaluation(repetitions=(body or EvaluationRequest()).repetitions)
    record_evaluation(runtime.db, report)
    return report


# ---------------------------------------------------------------------- settings
@router.get("/settings", tags=["settings"])
def get_settings(request: Request) -> dict[str, Any]:
    runtime = rt(request)
    settings = runtime.settings.get()
    return {
        "settings": settings.model_dump(mode="json"),
        "config_version": runtime.settings.config_version(),
        "provider": provider_status(),
        "tools": tools(request),
        "notes": {
            "intervention": "Human intervention is always enforced by the API. It can only be disabled inside the "
                            "evaluation harness for the O2-baseline ablation.",
            "risk_overrides": "Tool risk can be raised but never lowered below its registered level.",
        },
    }


@router.put("/settings", tags=["settings"])
def put_settings(body: SettingsUpdate, request: Request,
                 admin: dict[str, Any] = Depends(require_role("admin"))) -> dict[str, Any]:
    runtime = rt(request)
    runtime.settings.update(body.settings, admin["full_name"][:64])
    return get_settings(request)


# ---------------------------------------------------------------------- demo
@router.post("/demo/seed", tags=["demo"])
def seed(request: Request, _: dict[str, Any] = Depends(require_role("expert", "admin"))) -> dict[str, Any]:
    from app.demo.seed import seed_demo

    runtime = rt(request)
    return seed_demo(runtime.db.path, runtime if runtime.db.path == ":memory:" else None)
