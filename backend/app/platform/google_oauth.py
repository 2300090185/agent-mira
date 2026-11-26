"""Sign in with Google (OpenID Connect, authorization-code flow with PKCE).

Configuration comes only from environment variables (see docs/GOOGLE_SIGN_IN.md):
    AIML66_GOOGLE_CLIENT_ID, AIML66_GOOGLE_CLIENT_SECRET, AIML66_GOOGLE_REDIRECT_URI
When they are not set, Google sign-in is reported as disabled and nothing is called.

Security:
* ``state`` is random, stored server-side, single use and valid for 10 minutes (CSRF protection).
* PKCE (S256) binds the authorization code to this server's verifier.
* The ID token is received directly from Google's token endpoint over TLS with the
  client secret (OIDC Core 3.1.3.7 permits TLS server validation in place of a
  signature check in this case). We still validate ``iss``, ``aud``, ``exp`` and
  require ``email_verified``.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Callable

from app.core.clock import Clock
from app.persistence.db import Database

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
VALID_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}
STATE_TTL = timedelta(minutes=10)
DEFAULT_REDIRECT = "http://localhost:8000/api/auth/google/callback"


class GoogleOAuthError(Exception):
    """Carries a short, user-safe code shown on the sign-in page."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(detail or code)
        self.code = code


@dataclass
class GoogleConfig:
    client_id: str
    client_secret: str
    redirect_uri: str

    @classmethod
    def from_env(cls) -> "GoogleConfig | None":
        cid = os.environ.get("AIML66_GOOGLE_CLIENT_ID", "").strip()
        secret = os.environ.get("AIML66_GOOGLE_CLIENT_SECRET", "").strip()
        if not cid or not secret:
            return None
        return cls(cid, secret, os.environ.get("AIML66_GOOGLE_REDIRECT_URI", "").strip() or DEFAULT_REDIRECT)


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def decode_jwt_payload(token: str) -> dict[str, Any]:
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return json.loads(base64.urlsafe_b64decode(payload.encode("ascii")))
    except (IndexError, ValueError) as exc:
        raise GoogleOAuthError("bad_token", "malformed ID token") from exc


def safe_next(path: str | None) -> str:
    path = path or "/app"
    return path if path.startswith("/") and not path.startswith("//") and "\\" not in path else "/app"


def _post_form(url: str, data: dict[str, str]) -> dict[str, Any]:
    body = urllib.parse.urlencode(data).encode("ascii")
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310 - fixed https URL
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise GoogleOAuthError("exchange_failed", f"Google token endpoint returned HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise GoogleOAuthError("google_unreachable", "could not reach Google") from exc


class GoogleOAuth:
    def __init__(self, db: Database, clock: Clock,
                 config_provider: Callable[[], GoogleConfig | None] = GoogleConfig.from_env,
                 http_post: Callable[[str, dict[str, str]], dict[str, Any]] = _post_form) -> None:
        self.db = db
        self.clock = clock
        self.config_provider = config_provider
        self.http_post = http_post

    @property
    def config(self) -> GoogleConfig | None:
        return self.config_provider()

    def start(self, next_path: str | None) -> str:
        cfg = self.config
        if cfg is None:
            raise GoogleOAuthError("google_not_configured")
        now = self.clock.now()
        self.db.execute("DELETE FROM oauth_states WHERE created_at < ?", ((now - STATE_TTL).isoformat(timespec="microseconds"),))
        state = secrets.token_urlsafe(24)
        verifier = secrets.token_urlsafe(48)
        self.db.insert("oauth_states", {"state": state, "code_verifier": verifier, "next_path": safe_next(next_path),
                                        "created_at": now.isoformat(timespec="microseconds")})
        params = {
            "client_id": cfg.client_id, "redirect_uri": cfg.redirect_uri, "response_type": "code",
            "scope": "openid email profile", "state": state, "prompt": "select_account",
            "code_challenge": _b64url(hashlib.sha256(verifier.encode("ascii")).digest()), "code_challenge_method": "S256",
        }
        return f"{AUTH_URL}?{urllib.parse.urlencode(params)}"

    def finish(self, code: str | None, state: str | None) -> tuple[dict[str, Any], str]:
        cfg = self.config
        if cfg is None:
            raise GoogleOAuthError("google_not_configured")
        if not state:
            raise GoogleOAuthError("invalid_state")
        row = self.db.query_one("SELECT * FROM oauth_states WHERE state=?", (state,))
        if row is None or self.db.execute("DELETE FROM oauth_states WHERE state=?", (state,)) != 1:
            raise GoogleOAuthError("invalid_state", "unknown or already used state")
        if self.clock.now() - datetime.fromisoformat(row["created_at"]) > STATE_TTL:
            raise GoogleOAuthError("expired_state")
        if not code:
            raise GoogleOAuthError("missing_code")
        tokens = self.http_post(TOKEN_URL, {
            "code": code, "client_id": cfg.client_id, "client_secret": cfg.client_secret,
            "redirect_uri": cfg.redirect_uri, "grant_type": "authorization_code", "code_verifier": row["code_verifier"],
        })
        if "id_token" not in tokens:
            raise GoogleOAuthError("exchange_failed", "no ID token returned")
        claims = decode_jwt_payload(tokens["id_token"])
        if claims.get("iss") not in VALID_ISSUERS:
            raise GoogleOAuthError("bad_token", "unexpected issuer")
        aud = claims.get("aud")
        if aud != cfg.client_id and not (isinstance(aud, list) and cfg.client_id in aud):
            raise GoogleOAuthError("bad_token", "token was issued for another application")
        if float(claims.get("exp", 0)) < self.clock.now().timestamp():
            raise GoogleOAuthError("bad_token", "token expired")
        if not claims.get("sub") or not claims.get("email"):
            raise GoogleOAuthError("bad_token", "token has no account id or email")
        if claims.get("email_verified") not in (True, "true"):
            raise GoogleOAuthError("email_not_verified")
        return claims, row["next_path"]
