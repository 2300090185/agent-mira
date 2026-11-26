"""FastAPI application entry point.

Run from the repository root:
    python -m uvicorn app.main:app --app-dir backend --port 8000
Then open http://127.0.0.1:8000 (dashboard) or http://127.0.0.1:8000/docs (API).
"""
from __future__ import annotations

import logging
import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from app.api.deps import require_user
from app.api.platform_routes import public_router
from app.api.routes import router
from app.approvals.service import ApprovalError
from app.config import APP_VERSION, DEFAULT_DB_PATH, FRONTEND_DIR
from app.core.clock import Clock
from app.orchestration.runtime import build_runtime
from app.orchestration.services import SettingsError, ThreadDispatcher
from app.orchestration.task_manager import TaskValidationError
from app.platform.auth import AuthError

logging.basicConfig(level=os.environ.get("AIML66_LOG_LEVEL", "INFO"))
log = logging.getLogger("aiml66")


def create_app(
    db_path: str | Path | None = None,
    *,
    dispatcher: Any | None = None,
    pacing: bool = True,
    clock: Clock | None = None,
    sweeper: bool = True,
) -> FastAPI:
    db_path = db_path or os.environ.get("AIML66_DB_PATH") or DEFAULT_DB_PATH
    runtime = build_runtime(db_path, clock=clock, dispatcher=dispatcher or ThreadDispatcher(), pacing=pacing)
    if os.environ.get("AIML66_SEED_ON_START") == "1" and not runtime.db.scalar("SELECT COUNT(*) FROM users WHERE is_demo=1"):
        # Hosts with an ephemeral disk (e.g. Render free tier) start from an empty database on each deploy.
        from app.demo.seed import seed_demo

        log.info("empty database - seeding demo records (AIML66_SEED_ON_START=1)")
        seed_demo(str(runtime.db.path))
    stop = threading.Event()

    def sweep() -> None:
        # Fail-closed approval timeouts: expire stale approvals every few seconds.
        while not stop.wait(3.0):
            try:
                runtime.approvals.expire_stale()
            except Exception:  # noqa: BLE001
                log.exception("approval sweeper failed")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        thread = None
        if sweeper:
            thread = threading.Thread(target=sweep, name="approval-sweeper", daemon=True)
            thread.start()
        log.info("AIML-66 backend ready - database: %s", runtime.db.path)
        yield
        stop.set()
        if hasattr(runtime.dispatcher, "shutdown"):
            runtime.dispatcher.shutdown()

    app = FastAPI(
        title="AIML-66 Event-Driven Multi-Agent Coordination API",
        version=APP_VERSION,
        description="Termination control (O2), human intervention (O3), auditable event-driven execution (O4) "
                    "and evaluation (O5). Agents use a deterministic SIMULATED provider, not an LLM.",
        lifespan=lifespan,
    )
    app.state.runtime = runtime
    origins = os.environ.get("AIML66_CORS_ORIGINS", "http://localhost:8000,http://127.0.0.1:8000,http://localhost:5173")
    app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in origins.split(",") if o.strip()],
                       allow_methods=["GET", "POST", "PUT", "PATCH"], allow_credentials=True, allow_headers=["Content-Type"])

    @app.exception_handler(ApprovalError)
    async def _approval_error(_: Request, exc: ApprovalError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})

    @app.exception_handler(AuthError)
    async def _auth_error(_: Request, exc: AuthError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})

    @app.exception_handler(TaskValidationError)
    async def _task_error(_: Request, exc: TaskValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": exc.issues})

    @app.exception_handler(SettingsError)
    async def _settings_error(_: Request, exc: SettingsError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    @app.exception_handler(ValidationError)
    async def _pydantic_error(_: Request, exc: ValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": exc.errors(include_url=False)})

    @app.exception_handler(KeyError)
    async def _key_error(_: Request, exc: KeyError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc).strip("'\"")})

    @app.exception_handler(ValueError)
    async def _value_error(_: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    app.include_router(public_router)
    app.include_router(router, dependencies=[Depends(require_user)])

    pages = {"/app": "app.html", "/signin": "signin.html", "/signup": "signup.html"}
    for route, filename in pages.items():
        def page(filename: str = filename) -> FileResponse:
            return FileResponse(FRONTEND_DIR / filename)
        app.add_api_route(route, page, methods=["GET"], include_in_schema=False)

    if FRONTEND_DIR.exists():
        app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
    return app


app = create_app() if os.environ.get("AIML66_NO_AUTO_APP") != "1" else None
