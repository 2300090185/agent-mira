"""Identifiers, JSON helpers, secret redaction and light text processing."""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from typing import Any


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def dumps(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, default=str, ensure_ascii=False)


def loads(text: str | None, default: Any = None) -> Any:
    if text is None or text == "":
        return default
    return json.loads(text)


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canonical_hash(obj: Any) -> str:
    return sha256_hex(json.dumps(obj, sort_keys=True, default=str, separators=(",", ":"), ensure_ascii=False))


# --------------------------------------------------------------------------- redaction
REDACTED = "***REDACTED***"
_SECRET_KEY_RE = re.compile(r"(pass(word)?|secret|token|api[_-]?key|authorization|credential|private[_-]?key)", re.I)
_SECRET_VALUE_RES = [
    re.compile(r"sk-[A-Za-z0-9_\-]{12,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{8,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"(?i)(password|passwd|pwd)\s*[:=]\s*\S+"),
]


def redact_text(value: str) -> str:
    for pattern in _SECRET_VALUE_RES:
        value = pattern.sub(REDACTED, value)
    return value


def redact(obj: Any) -> Any:
    """Return a JSON-native deep copy with secrets removed."""
    if isinstance(obj, dict):
        out = {}
        for key, val in obj.items():
            if isinstance(key, str) and _SECRET_KEY_RE.search(key):
                out[str(key)] = REDACTED
            else:
                out[str(key)] = redact(val)
        return out
    if isinstance(obj, (list, tuple, set)):
        return [redact(v) for v in obj]
    if isinstance(obj, str):
        return redact_text(obj)
    if obj is None or isinstance(obj, (bool, int, float)):
        return obj
    return redact_text(str(obj))


def truncate(text: str, limit: int = 400) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


# --------------------------------------------------------------------------- text
STOPWORDS = set(
    """a an the and or but if then else of to in on for from by with without about into over under
    is are was were be been being it its this that these those there their they them we our you your
    i me my he she his her as at so such than too very can could should would will shall may might must
    do does did done have has had having not no nor only own same just also any all each every both few
    more most other some what which who whom whose why how when where while up down out off again further
    once here please kindly using use via per make makes made get gets got let lets until keep""".split()
)
_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9\-]*")


def tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def stem(token: str) -> str:
    for suffix in ("ations", "ation", "ings", "ing", "ies", "ers", "ed", "es", "er", "s"):
        if len(token) > len(suffix) + 3 and token.endswith(suffix):
            if suffix == "ies":
                return token[: -len(suffix)] + "y"
            return token[: -len(suffix)]
    return token


def content_tokens(text: str) -> list[str]:
    return [t for t in tokenize(text) if t not in STOPWORDS and len(t) > 2 and not t.isdigit()]


def stemmed_tokens(text: str) -> list[str]:
    return [stem(t) for t in content_tokens(text)]


def estimate_tokens(text: str) -> int:
    """Rough token estimate (words x 1.3). Labelled 'estimated' everywhere it is shown."""
    return int(len(text.split()) * 1.3) + 1
