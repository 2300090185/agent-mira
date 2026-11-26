"""Session and role dependencies for the API."""
from __future__ import annotations

import os
from typing import Any, Callable

from fastapi import Depends, HTTPException, Request

COOKIE_NAME = "aiml66_session"


def cookie_secure() -> bool:
    """Set AIML66_COOKIE_SECURE=1 when the platform is served over HTTPS."""
    return os.environ.get("AIML66_COOKIE_SECURE", "0") == "1"


def current_user(request: Request) -> dict[str, Any] | None:
    user = request.app.state.runtime.auth.user_for_token(request.cookies.get(COOKIE_NAME))
    request.state.user = user
    return user


def require_user(request: Request) -> dict[str, Any]:
    user = current_user(request)
    if user is None:
        raise HTTPException(status_code=401, detail="Please sign in to use the platform.")
    return user


def require_role(*roles: str) -> Callable[..., dict[str, Any]]:
    def dependency(user: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
        if user["role"] not in roles:
            raise HTTPException(status_code=403, detail=f"This action requires the {' or '.join(roles)} role.")
        return user

    return dependency
