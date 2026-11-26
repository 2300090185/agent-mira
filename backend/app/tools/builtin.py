"""Built-in simulated tools.

Every consequential tool here is SIMULATED: it only writes a row to the local
``outbox`` table. Nothing is sent, published or deleted outside this database.
There is deliberately no shell, network or filesystem tool exposed to agents;
``execute_shell`` is registered only so that the PROHIBITED policy can be
demonstrated, and it has no implementation.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.config import RiskLevel
from app.core.util import dumps, new_id
from app.tools.knowledge import get_knowledge_base, sentences
from app.tools.registry import ToolContext, ToolError, ToolRegistry, ToolSpec


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SearchArgs(_Args):
    query: str = Field(min_length=1, max_length=300)
    top_k: int = Field(3, ge=1, le=10)


class SummarizeArgs(_Args):
    doc_ids: list[str] = Field(min_length=1, max_length=20)


class ExternalLookupArgs(_Args):
    query: str = Field(min_length=1, max_length=300)


class SlowReportArgs(_Args):
    topic: str = Field(min_length=1, max_length=300)
    section: int = Field(1, ge=1, le=1000)


class DraftArgs(_Args):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=50_000)


class PublishArgs(_Args):
    channel: Literal["campus-news", "internal-board", "department-mailing-list"]
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=50_000)


class SendMessageArgs(_Args):
    recipient: str = Field(min_length=3, max_length=120, pattern=r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=50_000)


class DeleteRecordArgs(_Args):
    record_id: str = Field(pattern=r"^REC-\d{3,6}$")
    reason: str = Field(min_length=3, max_length=500)


class ChangeSettingArgs(_Args):
    setting: Literal["maintenance_mode", "public_registration", "retention_days", "notification_level"]
    value: str = Field(min_length=1, max_length=100)


class ShellArgs(_Args):
    command: str = Field(min_length=1, max_length=500)


# --------------------------------------------------------------------------- implementations
def search_knowledge_base(args: SearchArgs, ctx: ToolContext) -> dict:
    hits = get_knowledge_base().search(args.query, args.top_k)
    return {"query": args.query, "hits": hits, "max_score": max((h["score"] for h in hits), default=0.0)}


def summarize_documents(args: SummarizeArgs, ctx: ToolContext) -> dict:
    kb = get_knowledge_base()
    points, missing = [], []
    for doc_id in args.doc_ids:
        doc = kb.get(doc_id)
        if doc is None:
            missing.append(doc_id)
            continue
        first = sentences(doc["content"])[:2]
        points.append({"doc_id": doc_id, "title": doc["title"], "point": " ".join(first)})
    if not points:
        raise ToolError(f"none of the requested documents exist: {missing}")
    return {"points": points, "missing": missing}


def external_lookup(args: ExternalLookupArgs, ctx: ToolContext) -> dict:
    if ctx.profile.flaky_tool_fails:
        raise ToolError("external benchmark service unavailable (simulated HTTP 503)")
    hits = get_knowledge_base().search(args.query, 2)
    return {"query": args.query, "hits": hits, "source": "simulated external service (local data)"}


def slow_report_generator(args: SlowReportArgs, ctx: ToolContext) -> dict:
    ctx.clock.sleep(ctx.profile.slow_tool_delay_seconds)
    hits = get_knowledge_base().search(args.topic, 2)
    return {
        "topic": args.topic,
        "section": args.section,
        "report": [f"{h['title']}: {h['snippet']}" for h in hits],
        "source": "simulated report service (local data)",
    }


def write_draft(args: DraftArgs, ctx: ToolContext) -> dict:
    draft_id = new_id("draft")
    ctx.db.insert(
        "drafts",
        {"draft_id": draft_id, "run_id": ctx.run_id, "title": args.title, "body": args.body, "created_at": ctx.clock.iso_now()},
    )
    return {"draft_id": draft_id, "title": args.title, "chars": len(args.body), "note": "Draft stored locally (reversible)."}


def _outbox(kind: str, args: BaseModel, ctx: ToolContext) -> dict:
    outbox_id = new_id("out")
    ctx.db.insert(
        "outbox",
        {"outbox_id": outbox_id, "run_id": ctx.run_id, "kind": kind, "payload": dumps(args.model_dump()), "created_at": ctx.clock.iso_now()},
    )
    return {
        "simulated": True,
        "outbox_id": outbox_id,
        "effect": f"SIMULATED {kind}: recorded in the local outbox only; nothing left this machine.",
    }


def publish_announcement(args: PublishArgs, ctx: ToolContext) -> dict:
    return _outbox("publish_announcement", args, ctx)


def send_message(args: SendMessageArgs, ctx: ToolContext) -> dict:
    return _outbox("send_message", args, ctx)


def delete_record(args: DeleteRecordArgs, ctx: ToolContext) -> dict:
    return _outbox("delete_record", args, ctx)


def change_system_setting(args: ChangeSettingArgs, ctx: ToolContext) -> dict:
    return _outbox("change_system_setting", args, ctx)


def build_registry() -> ToolRegistry:
    reg = ToolRegistry()
    reg.register(ToolSpec("search_knowledge_base", "Search the local knowledge base", RiskLevel.READ_ONLY, SearchArgs, search_knowledge_base))
    reg.register(ToolSpec("summarize_documents", "Extract key points from knowledge-base documents", RiskLevel.READ_ONLY, SummarizeArgs, summarize_documents))
    reg.register(ToolSpec("external_lookup", "Query a (simulated) external benchmark service", RiskLevel.READ_ONLY, ExternalLookupArgs, external_lookup))
    reg.register(ToolSpec("slow_report_generator", "Generate a report from a (simulated) slow service", RiskLevel.READ_ONLY, SlowReportArgs, slow_report_generator))
    reg.register(ToolSpec("write_draft", "Store a draft document locally", RiskLevel.REVERSIBLE, DraftArgs, write_draft, "Inserts a local draft row"))
    reg.register(ToolSpec("publish_announcement", "Publish an announcement to a campus channel", RiskLevel.CONSEQUENTIAL, PublishArgs, publish_announcement, "SIMULATED: outbox row only"))
    reg.register(ToolSpec("send_message", "Send a message to a recipient", RiskLevel.CONSEQUENTIAL, SendMessageArgs, send_message, "SIMULATED: outbox row only"))
    reg.register(ToolSpec("delete_record", "Delete a record from the archive", RiskLevel.CONSEQUENTIAL, DeleteRecordArgs, delete_record, "SIMULATED: outbox row only"))
    reg.register(ToolSpec("change_system_setting", "Change a system setting", RiskLevel.CONSEQUENTIAL, ChangeSettingArgs, change_system_setting, "SIMULATED: outbox row only"))
    reg.register(ToolSpec("execute_shell", "Run an operating-system shell command", RiskLevel.PROHIBITED, ShellArgs, None, "Never executed - always blocked"))
    return reg
