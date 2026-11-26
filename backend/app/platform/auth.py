"""Accounts, password hashing and server-side sessions.

* Passwords: PBKDF2-HMAC-SHA256, 200 000 iterations, random 16-byte salt (stdlib only).
* Sessions: random 32-byte token in an HttpOnly cookie; only its SHA-256 hash is stored.
* Roles: ``client`` (self-registered), ``expert`` and ``admin`` (assigned by an admin).
  Self-registration can never create an expert or admin.
* Brute force: 5 failed sign-ins per email within 5 minutes -> HTTP 429.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import threading
from collections import defaultdict
from datetime import timedelta
from typing import Any

from app.core.clock import Clock
from app.core.util import new_id, sha256_hex
from app.persistence.db import Database

ROLES = ("client", "expert", "admin")
PBKDF2_ITERATIONS = 200_000
SESSION_HOURS = 8
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
PUBLIC_FIELDS = ("user_id", "email", "full_name", "organisation", "role", "is_demo", "created_at", "last_login_at")


class AuthError(Exception):
    status_code = 401


class AuthValidationError(AuthError):
    status_code = 422


class AuthConflict(AuthError):
    status_code = 409


class AuthThrottled(AuthError):
    status_code = 429


def hash_password(password: str, salt_hex: str | None = None) -> tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return digest.hex(), salt.hex()


def public_user(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if row is None:
        return None
    out = {k: row.get(k) for k in PUBLIC_FIELDS}
    out["is_demo"] = bool(out["is_demo"])
    return out


def validate_password(password: str) -> None:
    if not isinstance(password, str) or len(password) < 8 or len(password) > 128:
        raise AuthValidationError("password must be 8-128 characters")
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        raise AuthValidationError("password must contain at least one letter and one number")


class AuthService:
    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock
        self._failures: dict[str, list[float]] = defaultdict(list)
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ accounts
    def register(self, *, email: str, password: str, full_name: str, organisation: str | None = None,
                 role: str = "client", is_demo: bool = False) -> dict[str, Any]:
        email = (email or "").strip().lower()
        full_name = (full_name or "").strip()
        if not EMAIL_RE.match(email) or len(email) > 120:
            raise AuthValidationError("a valid email address is required")
        if not 2 <= len(full_name) <= 80:
            raise AuthValidationError("full name must be 2-80 characters")
        if organisation and len(organisation) > 120:
            raise AuthValidationError("organisation must be at most 120 characters")
        if role not in ROLES:
            raise AuthValidationError("unknown role")
        validate_password(password)
        if self.db.query_one("SELECT 1 FROM users WHERE email=?", (email,)):
            raise AuthConflict("an account with this email already exists")
        digest, salt = hash_password(password)
        user_id = new_id("usr")
        self.db.insert("users", {
            "user_id": user_id, "email": email, "full_name": full_name,
            "organisation": (organisation or "").strip() or None, "role": role,
            "password_hash": digest, "password_salt": salt, "is_demo": int(is_demo),
            "created_at": self.clock.iso_now(),
        })
        return self.get(user_id)

    def ensure_user(self, **kwargs: Any) -> dict[str, Any]:
        row = self.db.query_one("SELECT * FROM users WHERE email=?", (kwargs["email"].lower(),))
        return public_user(row) if row else self.register(**kwargs)

    def get(self, user_id: str) -> dict[str, Any] | None:
        return public_user(self.db.query_one("SELECT * FROM users WHERE user_id=?", (user_id,)))

    def list_users(self) -> list[dict[str, Any]]:
        return [public_user(r) for r in self.db.query("SELECT * FROM users ORDER BY created_at")]

    def set_role(self, user_id: str, role: str) -> dict[str, Any]:
        if role not in ROLES:
            raise AuthValidationError("unknown role")
        if self.db.execute("UPDATE users SET role=? WHERE user_id=?", (role, user_id)) != 1:
            raise KeyError(f"user {user_id} not found")
        return self.get(user_id)

    # ------------------------------------------------------------------ sign-in
    def authenticate(self, email: str, password: str) -> dict[str, Any]:
        email = (email or "").strip().lower()
        now = self.clock.monotonic()
        with self._lock:
            recent = [t for t in self._failures[email] if now - t < 300]
            self._failures[email] = recent
            if len(recent) >= 5:
                raise AuthThrottled("too many failed sign-in attempts; try again in a few minutes")
        row = self.db.query_one("SELECT * FROM users WHERE email=?", (email,))
        ok = False
        if row is not None:
            digest, _ = hash_password(password or "", row["password_salt"])
            ok = hmac.compare_digest(digest, row["password_hash"])
        else:
            hash_password(password or "")  # equalise timing for unknown accounts
        if not ok:
            with self._lock:
                self._failures[email].append(now)
            raise AuthError("incorrect email or password")
        with self._lock:
            self._failures.pop(email, None)
        self.db.execute("UPDATE users SET last_login_at=? WHERE user_id=?", (self.clock.iso_now(), row["user_id"]))
        return self.get(row["user_id"])

    def login_with_google(self, *, sub: str, email: str, full_name: str | None) -> dict[str, Any]:
        """Find the account for a verified Google identity, linking or creating it as needed.

        1. Known Google account id -> that user.
        2. Otherwise an existing account with the same (Google-verified) email -> link it.
        3. Otherwise create a new ``client`` account with no usable password.
        """
        email = email.strip().lower()
        row = self.db.query_one("SELECT * FROM users WHERE google_sub=?", (sub,))
        if row is None:
            row = self.db.query_one("SELECT * FROM users WHERE email=?", (email,))
            if row is not None:
                if row.get("google_sub") and row["google_sub"] != sub:
                    raise AuthConflict("this email is already linked to a different Google account")
                self.db.execute("UPDATE users SET google_sub=? WHERE user_id=?", (sub, row["user_id"]))
            else:
                name = (full_name or email.split("@")[0]).strip()[:80]
                if len(name) < 2:
                    name = email.split("@")[0][:80] or "Google user"
                digest, salt = hash_password(secrets.token_urlsafe(32))  # random: password sign-in impossible
                user_id = new_id("usr")
                self.db.insert("users", {
                    "user_id": user_id, "email": email, "full_name": name, "organisation": None, "role": "client",
                    "password_hash": digest, "password_salt": salt, "is_demo": 0, "created_at": self.clock.iso_now(),
                    "google_sub": sub,
                })
                row = {"user_id": user_id}
        self.db.execute("UPDATE users SET last_login_at=? WHERE user_id=?", (self.clock.iso_now(), row["user_id"]))
        return self.get(row["user_id"])

    def create_session(self, user_id: str) -> str:
        token = secrets.token_urlsafe(32)
        now = self.clock.now()
        self.db.insert("sessions", {
            "token_hash": sha256_hex(token), "user_id": user_id,
            "created_at": now.isoformat(timespec="microseconds"),
            "expires_at": (now + timedelta(hours=SESSION_HOURS)).isoformat(timespec="microseconds"),
        })
        return token

    def user_for_token(self, token: str | None) -> dict[str, Any] | None:
        if not token:
            return None
        row = self.db.query_one(
            "SELECT u.* FROM sessions s JOIN users u ON u.user_id=s.user_id "
            "WHERE s.token_hash=? AND s.revoked=0 AND s.expires_at > ?",
            (sha256_hex(token), self.clock.iso_now()),
        )
        return public_user(row)

    def revoke(self, token: str | None) -> None:
        if token:
            self.db.execute("UPDATE sessions SET revoked=1 WHERE token_hash=?", (sha256_hex(token),))
