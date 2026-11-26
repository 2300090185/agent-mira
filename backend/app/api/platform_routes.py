"""Platform endpoints: health, auth, services, expert consultations, users."""
from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

from app.agents.provider import provider_status
from app.api.deps import COOKIE_NAME, cookie_secure, current_user, require_role, require_user
from app.config import APP_VERSION, SCHEMA_VERSION
from app.core.util import loads
from app.platform.auth import SESSION_HOURS
from app.platform.catalog import SERVICES
from app.platform.auth import AuthError
from app.platform.consultations import ConsultationCreate, ConsultationError, ConsultationUpdate
from app.platform.google_oauth import GoogleOAuthError

public_router = APIRouter(prefix="/api")


def _rt(request: Request):
    return request.app.state.runtime


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: str = Field(min_length=2, max_length=80)
    email: str = Field(min_length=5, max_length=120)
    password: str = Field(min_length=8, max_length=128)
    organisation: str | None = Field(None, max_length=120)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=120)
    password: str = Field(min_length=1, max_length=128)


class RoleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str


def _start_session(request: Request, response: Response, user: dict[str, Any]) -> dict[str, Any]:
    token = _rt(request).auth.create_session(user["user_id"])
    response.set_cookie(COOKIE_NAME, token, httponly=True, samesite="lax", secure=cookie_secure(),
                        max_age=SESSION_HOURS * 3600, path="/")
    return {"user": user}


# ------------------------------------------------------------------ meta
@public_router.get("/health", tags=["meta"])
def health(request: Request) -> dict[str, Any]:
    runtime = _rt(request)
    db_ok = runtime.db.scalar("SELECT 1") == 1
    return {"status": "ok" if db_ok else "degraded", "version": APP_VERSION, "event_schema_version": SCHEMA_VERSION,
            "database": "ok" if db_ok else "error", "provider": provider_status()["active_provider"],
            "provider_is_simulated": True, "time": runtime.clock.iso_now()}


@public_router.get("/public/services", tags=["public"])
def services() -> list[dict[str, Any]]:
    return SERVICES


@public_router.get("/public/summary", tags=["public"])
def public_summary(request: Request) -> dict[str, Any]:
    """Aggregate, non-personal numbers for the home page."""
    db = _rt(request).db
    latest = db.query_one("SELECT summary, created_at FROM evaluations ORDER BY created_at DESC LIMIT 1")
    kpis = loads(latest["summary"], {}).get("kpis", {}) if latest else {}
    return {
        "label": "Live counts from this deployment (includes labelled demo data)",
        "runs": db.scalar("SELECT COUNT(*) FROM runs") or 0,
        "runs_stopped_by_limits": db.scalar("SELECT COUNT(*) FROM runs WHERE status='TERMINATED_LIMIT_REACHED'") or 0,
        "actions_reviewed_by_humans": db.scalar("SELECT COUNT(*) FROM approvals WHERE status!='PENDING'") or 0,
        "audited_events": db.scalar("SELECT COUNT(*) FROM events") or 0,
        "evaluation": {"measured_at": latest["created_at"], "task_success_candidate": kpis.get("KPI-1", {}).get("candidate"),
                       "task_success_baseline": kpis.get("KPI-1", {}).get("baseline")} if latest else None,
    }


# ------------------------------------------------------------------ auth
@public_router.post("/auth/register", status_code=201, tags=["auth"])
def register(body: RegisterRequest, request: Request, response: Response) -> dict[str, Any]:
    user = _rt(request).auth.register(email=body.email, password=body.password, full_name=body.full_name,
                                      organisation=body.organisation, role="client")
    return _start_session(request, response, user)


@public_router.post("/auth/login", tags=["auth"])
def login(body: LoginRequest, request: Request, response: Response) -> dict[str, Any]:
    user = _rt(request).auth.authenticate(body.email, body.password)
    return _start_session(request, response, user)


@public_router.post("/auth/logout", tags=["auth"])
def logout(request: Request, response: Response) -> dict[str, Any]:
    _rt(request).auth.revoke(request.cookies.get(COOKIE_NAME))
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"signed_out": True}


@public_router.get("/auth/me", tags=["auth"])
def me(user: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
    return {"user": user}


@public_router.get("/auth/session", tags=["auth"])
def session(request: Request) -> dict[str, Any]:
    """Like /auth/me but returns 200 with user=null when signed out (used by public pages)."""
    return {"user": current_user(request)}


# ------------------------------------------------------------------ sign in with Google
def _signin_error(code: str) -> RedirectResponse:
    return RedirectResponse(f"/signin?error={code}", status_code=303)


@public_router.get("/auth/google/status", tags=["auth"])
def google_status(request: Request) -> dict[str, Any]:
    cfg = _rt(request).google.config
    return {"enabled": cfg is not None, "redirect_uri": cfg.redirect_uri if cfg else None}


@public_router.get("/auth/google/start", tags=["auth"], include_in_schema=True)
def google_start(request: Request, next: str | None = None) -> RedirectResponse:  # noqa: A002 - query name
    try:
        return RedirectResponse(_rt(request).google.start(next), status_code=303)
    except GoogleOAuthError as exc:
        return _signin_error(exc.code)


@public_router.get("/auth/google/callback", tags=["auth"])
def google_callback(request: Request, code: str | None = None, state: str | None = None,
                    error: str | None = None) -> RedirectResponse:
    if error:  # e.g. the person pressed Cancel on Google's screen
        return _signin_error("google_cancelled" if error == "access_denied" else "google_error")
    runtime = _rt(request)
    try:
        claims, next_path = runtime.google.finish(code, state)
        user = runtime.auth.login_with_google(sub=str(claims["sub"]), email=claims["email"], full_name=claims.get("name"))
    except GoogleOAuthError as exc:
        return _signin_error(exc.code)
    except AuthError:
        return _signin_error("account_conflict")
    response = RedirectResponse(next_path, status_code=303)
    _start_session(request, response, user)
    return response


@public_router.get("/auth/demo-accounts", tags=["auth"])
def demo_accounts(request: Request) -> list[dict[str, Any]]:
    """Quick-fill demo accounts on the sign-in page - only for local requests in demo mode."""
    local = request.client is not None and request.client.host in ("127.0.0.1", "::1", "localhost", "testclient")
    if os.environ.get("AIML66_DEMO_MODE", "1") != "1" or not local:
        return []
    from app.demo.seed import DEMO_USERS

    db = _rt(request).db
    locked = bool(os.environ.get("AIML66_ADMIN_PASSWORD", "").strip())
    return [{"email": u["email"], "password": u["password"], "role": u["role"], "full_name": u["full_name"]}
            for u in DEMO_USERS if not (locked and u["role"] == "admin")
            if db.query_one("SELECT 1 FROM users WHERE email=?", (u["email"],))]


# ------------------------------------------------------------------ talk to an expert
@public_router.post("/consultations", status_code=201, tags=["expert"])
def create_consultation(body: ConsultationCreate, request: Request) -> dict[str, Any]:
    user = current_user(request)
    source = request.client.host if request.client else "unknown"
    try:
        row = _rt(request).consultations.create(body, user=user, source=source)
    except ConsultationError as exc:
        raise HTTPException(status_code=429 if "too many" in str(exc) else 400, detail=str(exc)) from exc
    return {"reference": row["reference"], "status": row["status"], "preferred_contact": row["preferred_contact"],
            "message": "Thank you - an expert will contact you using your preferred method."}


@public_router.get("/consultations", tags=["expert"])
def list_consultations(request: Request, status: str | None = None,
                       user: dict[str, Any] = Depends(require_user)) -> list[dict[str, Any]]:
    return _rt(request).consultations.list(status=status, user=user)


@public_router.patch("/consultations/{consultation_id}", tags=["expert"])
def update_consultation(consultation_id: str, body: ConsultationUpdate, request: Request,
                        user: dict[str, Any] = Depends(require_role("expert", "admin"))) -> dict[str, Any]:
    return _rt(request).consultations.update(consultation_id, body, user)


# ------------------------------------------------------------------ users (admin)
@public_router.get("/users", tags=["admin"])
def list_users(request: Request, _: dict[str, Any] = Depends(require_role("admin"))) -> list[dict[str, Any]]:
    return _rt(request).auth.list_users()


@public_router.put("/users/{user_id}/role", tags=["admin"])
def set_role(user_id: str, body: RoleRequest, request: Request,
             admin: dict[str, Any] = Depends(require_role("admin"))) -> dict[str, Any]:
    if user_id == admin["user_id"] and body.role != "admin":
        raise HTTPException(status_code=400, detail="You cannot remove your own admin role.")
    return _rt(request).auth.set_role(user_id, body.role)
