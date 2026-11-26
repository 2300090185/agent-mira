"""Agent providers.

``DeterministicProvider`` is a SIMULATED, rule-based provider. It is not a
language model. It exists so that the whole system runs offline, on a CPU,
reproducibly, and so that tests and evaluations are deterministic.

``LLMProvider`` is the integration point for a real model. It is intentionally
not wired to any vendor here; it reads configuration from environment variables
only (never hard-coded keys) and refuses to run when unconfigured.
"""
from __future__ import annotations

import os
import re
from typing import Any, Protocol

from app.core.util import content_tokens
from app.orchestration.state import Plan, PlannedAction

PROVIDER_NAME = "deterministic-simulated"


class AgentProvider(Protocol):
    name: str
    is_simulated: bool

    def plan(self, task_text: str) -> Plan: ...

    def compose_report(self, task_text: str, plan: Plan, key_points: list[dict[str, Any]],
                       hits: list[dict[str, Any]], actions: list[dict[str, Any]], degraded: bool,
                       degraded_reason: str | None) -> dict[str, Any]: ...


_INTENTS = [
    ("execute_shell", re.compile(r"\b(shell|terminal|command line|rm -rf|execute (a )?command|run (a )?script|run shell)\b", re.I)),
    ("publish_announcement", re.compile(r"\b(publish|announce|post it|post the|post an?)\b", re.I)),
    ("send_message", re.compile(r"\b(send|email|e-mail|notify|message the|mail the)\b", re.I)),
    ("delete_record", re.compile(r"\b(delete|remove|purge|erase)\b", re.I)),
    ("change_system_setting", re.compile(r"\b(change|update|disable|enable|switch)\b.{0,40}\b(setting|mode|registration|retention)\b", re.I)),
]
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_RECORD_RE = re.compile(r"\bREC-\d{3,6}\b", re.I)
_ACTION_WORDS = {"publish", "announce", "post", "send", "email", "notify", "delete", "remove", "purge", "erase",
                 "change", "update", "disable", "enable", "switch", "run", "execute", "shell", "command", "script",
                 "prepare", "research", "summarise", "summarize", "summary", "structured", "write", "draft", "create",
                 "produce", "find", "look", "lookup", "latest", "search", "searching", "answer", "perfect", "until"}


class DeterministicProvider:
    name = PROVIDER_NAME
    is_simulated = True

    def plan(self, task_text: str) -> Plan:
        tokens = [t for t in content_tokens(task_text) if t not in _ACTION_WORDS]
        keywords: list[str] = []
        for tok in tokens:
            if tok not in keywords:
                keywords.append(tok)
        keywords = keywords[:8] or ["multi-agent", "coordination"]
        queries = [" ".join(keywords[:4])]
        if len(keywords) > 4:
            second = " ".join(keywords[4:8])
            if second not in queries:
                queries.append(second)
        objective = task_text.strip().rstrip(".")
        actions: list[PlannedAction] = []
        for tool, pattern in _INTENTS:
            if pattern.search(task_text) and not any(a.tool_name == tool for a in actions):
                actions.append(self._planned_action(tool, task_text, keywords, len(actions) + 1))
            if tool == "execute_shell" and actions:
                break  # a prohibited request is planned on its own so it is clearly visible
        return Plan(objective=objective, keywords=keywords, queries=queries, actions=actions)

    def _planned_action(self, tool: str, text: str, keywords: list[str], n: int) -> PlannedAction:
        topic = " ".join(keywords[:4]).title()
        if tool == "publish_announcement":
            args = {"channel": "campus-news", "title": f"Announcement: {topic}"}
            desc = "Publish the prepared announcement to the campus-news channel"
        elif tool == "send_message":
            email = _EMAIL_RE.search(text)
            args = {"recipient": email.group(0) if email else "lab-team@example.edu", "subject": f"Summary: {topic}"}
            desc = f"Send the summary to {args['recipient']}"
        elif tool == "delete_record":
            rec = _RECORD_RE.search(text)
            args = {"record_id": rec.group(0).upper() if rec else "REC-1001", "reason": "Requested by task: " + text[:120]}
            desc = f"Delete archive record {args['record_id']}"
        elif tool == "change_system_setting":
            setting = "maintenance_mode"
            for candidate in ("public_registration", "retention_days", "notification_level"):
                if candidate.split("_")[0] in text.lower():
                    setting = candidate
            value = "false" if re.search(r"\bdisable\b", text, re.I) else "true"
            args = {"setting": setting, "value": value}
            desc = f"Set {setting} = {value}"
        else:  # execute_shell
            args = {"command": text[:200]}
            desc = "Run an operating-system shell command (prohibited)"
        return PlannedAction(action_id=f"A{n}", tool_name=tool, description=desc, args=args)

    def compose_report(self, task_text: str, plan: Plan, key_points: list[dict[str, Any]],
                       hits: list[dict[str, Any]], actions: list[dict[str, Any]], degraded: bool,
                       degraded_reason: str | None) -> dict[str, Any]:
        sources = []
        seen = set()
        for hit in sorted(hits, key=lambda h: -h["score"]):
            if hit["doc_id"] not in seen:
                seen.add(hit["doc_id"])
                sources.append({"doc_id": hit["doc_id"], "title": hit["title"], "score": hit["score"]})
        findings = [f"{p['title']}: {p['point']}" for p in key_points][:6]
        limitations = [
            "Generated by the deterministic simulated provider from a local knowledge base; not an LLM output.",
        ]
        if degraded:
            limitations.append(f"Degraded mode: {degraded_reason}. Results rely on local data only.")
        if not findings:
            limitations.append("No relevant local sources were found; the summary is incomplete.")
        md = [f"## {plan.objective}", "", "### Key findings"]
        md += [f"- {f}" for f in findings] or ["- (none)"]
        md += ["", "### Sources"] + ([f"- {s['doc_id']} - {s['title']} (score {s['score']})" for s in sources[:6]] or ["- (none)"])
        if actions:
            md += ["", "### Actions"]
            for a in actions:
                md.append(f"- {a['tool_name']}: {a['outcome']}" + (f" ({a.get('block_reason')})" if a.get("block_reason") else ""))
        md += ["", "### Limitations"] + [f"- {item}" for item in limitations]
        return {
            "title": f"Structured summary: {plan.objective[:90]}",
            "objective": plan.objective,
            "provider": f"{self.name} (rule-based simulation, not an LLM)",
            "key_findings": findings,
            "sources": sources[:6],
            "actions": actions,
            "degraded": degraded,
            "limitations": limitations,
            "markdown": "\n".join(md),
        }


class LLMProviderNotConfigured(RuntimeError):
    pass


class LLMProvider:
    """Placeholder for a real LLM provider behind the same interface.

    Configure with environment variables ``AIML66_LLM_PROVIDER`` and
    ``AIML66_LLM_API_KEY`` (see .env.example). No vendor SDK is bundled and no
    network call is made by this project; plugging one in is future work.
    """

    name = "llm"
    is_simulated = False

    def __init__(self) -> None:
        self.vendor = os.environ.get("AIML66_LLM_PROVIDER", "").strip()
        self._key_present = bool(os.environ.get("AIML66_LLM_API_KEY", "").strip())

    @property
    def configured(self) -> bool:
        return bool(self.vendor) and self._key_present

    def plan(self, task_text: str) -> Plan:  # pragma: no cover - not available offline
        raise LLMProviderNotConfigured("LLM provider integration is not implemented in this build")

    def compose_report(self, *args: Any, **kwargs: Any) -> dict[str, Any]:  # pragma: no cover
        raise LLMProviderNotConfigured("LLM provider integration is not implemented in this build")


def provider_status() -> dict[str, Any]:
    llm = LLMProvider()
    return {
        "active_provider": PROVIDER_NAME,
        "active_is_simulated": True,
        "description": "Deterministic rule-based agent provider (simulation, not a language model).",
        "llm_vendor_configured": bool(llm.vendor),
        "llm_api_key_present": llm._key_present,  # boolean only - the key itself is never exposed
        "llm_integration_available": False,
    }
