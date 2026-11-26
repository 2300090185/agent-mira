"""'Talk to an expert' requests.

Anyone (signed in or not) can submit a request from the website. Experts and
admins work the queue in the Expert Desk: assign, change status, add notes.
Clients see only their own requests. Contact details are personal data and are
only returned to experts/admins (and to the client who submitted them).
No email or SMS is sent by this build - the expert contacts the person directly.
"""
from __future__ import annotations

import threading
from collections import defaultdict
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.clock import Clock
from app.core.util import dumps, loads, new_id
from app.persistence.db import Database
from app.platform.catalog import SERVICE_IDS

STATUSES = ("NEW", "CONTACTED", "SCHEDULED", "CLOSED")


class ConsultationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=2, max_length=80)
    email: str = Field(max_length=120, pattern=r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
    phone: str | None = Field(None, max_length=20)
    organisation: str | None = Field(None, max_length=120)
    service: str = "general"
    preferred_contact: Literal["email", "phone", "video"] = "email"
    preferred_time: str | None = Field(None, max_length=80)
    message: str = Field(min_length=10, max_length=2000)
    consent: bool
    website: str | None = Field(None, max_length=200)  # honeypot - must stay empty

    @field_validator("service")
    @classmethod
    def _known_service(cls, v: str) -> str:
        if v not in SERVICE_IDS:
            raise ValueError("unknown service")
        return v

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        if v in (None, ""):
            return None
        import re
        if not re.fullmatch(r"[+0-9 ()\-]{7,20}", v):
            raise ValueError("phone may contain digits, spaces, +, - and brackets (7-20 characters)")
        return v

    @field_validator("consent")
    @classmethod
    def _consent(cls, v: bool) -> bool:
        if v is not True:
            raise ValueError("please agree to be contacted about this request")
        return v


class ConsultationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    status: Literal["NEW", "CONTACTED", "SCHEDULED", "CLOSED"] | None = None
    assign_to_me: bool = False
    note: str | None = Field(None, max_length=1000)


class ConsultationError(ValueError):
    pass


def decode(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {**row, "notes": loads(row["notes"], []), "is_demo": bool(row["is_demo"])}


class ConsultationService:
    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock
        self._recent: dict[str, list[float]] = defaultdict(list)
        self._lock = threading.Lock()

    def _throttle(self, source: str) -> None:
        now = self.clock.monotonic()
        with self._lock:
            recent = [t for t in self._recent[source] if now - t < 600]
            if len(recent) >= 5:
                raise ConsultationError("too many requests from this address; please try again later")
            recent.append(now)
            self._recent[source] = recent

    def create(self, data: ConsultationCreate, user: dict[str, Any] | None = None, source: str = "local",
               is_demo: bool = False, status: str = "NEW", created_at: str | None = None) -> dict[str, Any]:
        if data.website:
            raise ConsultationError("request rejected")
        if not is_demo:
            self._throttle(source)
        now = created_at or self.clock.iso_now()
        with self.db.transaction():
            count = self.db.scalar("SELECT COUNT(*) FROM consultations") or 0
            cid = new_id("cns")
            reference = f"REQ-{1001 + count}"
            self.db.insert("consultations", {
                "consultation_id": cid, "reference": reference, "user_id": user["user_id"] if user else None,
                "name": data.name, "email": data.email.lower(), "phone": data.phone, "organisation": data.organisation,
                "service": data.service, "preferred_contact": data.preferred_contact,
                "preferred_time": data.preferred_time, "message": data.message, "status": status,
                "notes": "[]", "is_demo": int(is_demo), "created_at": now, "updated_at": now,
            })
            self.db.insert("notifications", {
                "notification_id": new_id("ntf"), "run_id": None, "kind": "CONSULTATION_REQUESTED", "severity": "info",
                "message": f"New expert request {reference} ({data.service}) from {data.name}", "created_at": now,
            })
        return self.get(cid)

    def get(self, consultation_id: str) -> dict[str, Any]:
        row = decode(self.db.query_one("SELECT * FROM consultations WHERE consultation_id=?", (consultation_id,)))
        if row is None:
            raise KeyError(f"consultation {consultation_id} not found")
        return row

    def list(self, *, status: str | None = None, user: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        sql, params = "SELECT * FROM consultations WHERE 1=1", []
        if status:
            sql += " AND status=?"
            params.append(status)
        if user and user["role"] == "client":
            sql += " AND (user_id=? OR email=?)"
            params += [user["user_id"], user["email"]]
        sql += " ORDER BY created_at DESC"
        return [decode(r) for r in self.db.query(sql, params)]

    def update(self, consultation_id: str, change: ConsultationUpdate, actor: dict[str, Any]) -> dict[str, Any]:
        row = self.get(consultation_id)
        notes = row["notes"]
        now = self.clock.iso_now()
        assigned = row["assigned_to"]
        status = row["status"]
        if change.assign_to_me:
            assigned = actor["full_name"]
            notes.append({"at": now, "by": actor["full_name"], "text": "Assigned to me"})
        if change.status and change.status != status:
            notes.append({"at": now, "by": actor["full_name"], "text": f"Status {status} -> {change.status}"})
            status = change.status
        if change.note:
            notes.append({"at": now, "by": actor["full_name"], "text": change.note})
        self.db.execute(
            "UPDATE consultations SET status=?, assigned_to=?, notes=?, updated_at=? WHERE consultation_id=?",
            (status, assigned, dumps(notes), now, consultation_id),
        )
        return self.get(consultation_id)

    def counts(self) -> dict[str, int]:
        return {r["status"]: r["n"] for r in self.db.query("SELECT status, COUNT(*) AS n FROM consultations GROUP BY status")}
