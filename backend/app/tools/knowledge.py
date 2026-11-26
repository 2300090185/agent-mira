"""Local knowledge base used by the ResearchAgent (no network access)."""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.config import FIXTURES_DIR
from app.core.util import stemmed_tokens

KB_PATH = FIXTURES_DIR / "knowledge_base.json"


class KnowledgeBase:
    def __init__(self, path: Path = KB_PATH) -> None:
        data = json.loads(path.read_text(encoding="utf-8"))
        self.version = data.get("version", "unknown")
        self.docs: dict[str, dict[str, Any]] = {}
        self._tokens: dict[str, set[str]] = {}
        self._title_tokens: dict[str, set[str]] = {}
        for doc in data["documents"]:
            self.docs[doc["doc_id"]] = doc
            text = " ".join([doc["title"], " ".join(doc.get("tags", [])), doc["content"]])
            self._tokens[doc["doc_id"]] = set(stemmed_tokens(text))
            self._title_tokens[doc["doc_id"]] = set(stemmed_tokens(doc["title"] + " " + " ".join(doc.get("tags", []))))

    @property
    def vocabulary(self) -> set[str]:
        vocab: set[str] = set()
        for tokens in self._tokens.values():
            vocab |= tokens
        return vocab

    def search(self, query: str, top_k: int = 3) -> list[dict[str, Any]]:
        q = set(stemmed_tokens(query))
        if not q:
            return []
        scored = []
        for doc_id, tokens in self._tokens.items():
            overlap = len(q & tokens)
            if overlap == 0:
                continue
            title_bonus = 0.5 * len(q & self._title_tokens[doc_id])
            score = min(1.0, (overlap + title_bonus) / (1.5 * len(q)))
            scored.append((round(score, 4), doc_id))
        scored.sort(key=lambda item: (-item[0], item[1]))
        hits = []
        for score, doc_id in scored[:top_k]:
            doc = self.docs[doc_id]
            hits.append({"doc_id": doc_id, "title": doc["title"], "score": score, "snippet": first_sentence(doc["content"])})
        return hits

    def get(self, doc_id: str) -> dict[str, Any] | None:
        return self.docs.get(doc_id)


def first_sentence(text: str) -> str:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return parts[0] if parts else text


def sentences(text: str) -> list[str]:
    return [p for p in re.split(r"(?<=[.!?])\s+", text.strip()) if p]


@lru_cache(maxsize=1)
def get_knowledge_base() -> KnowledgeBase:
    return KnowledgeBase()
