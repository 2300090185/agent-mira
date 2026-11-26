"""Simple input-drift detector (NT-5).

Method: compare each task against a reference profile built from the local
knowledge base plus the development fixture tasks.

  oov_rate      fraction of content tokens not in the reference vocabulary
  length_z      |z-score| of the task length against reference task lengths
  non_ascii     fraction of non-ASCII characters
  drift_score = 0.7*oov_rate + 0.2*min(1, length_z/4) + 0.1*min(1, 5*non_ascii)

A second, post-hoc signal flags runs whose best retrieval score is below a floor.

Scope: this is a transparent heuristic for the demo. It does not prove
production-grade drift detection (see docs/limitations.md).
"""
from __future__ import annotations

import json
import statistics
from functools import lru_cache
from typing import Any

from app.config import FIXTURES_DIR
from app.core.util import stemmed_tokens, tokenize
from app.tools.knowledge import get_knowledge_base

REFERENCE_TASKS_PATH = FIXTURES_DIR / "eval_dev.json"
METHOD = "oov+length+charset heuristic v1"


@lru_cache(maxsize=1)
def reference_profile() -> dict[str, Any]:
    vocab = set(get_knowledge_base().vocabulary)
    lengths: list[int] = []
    if REFERENCE_TASKS_PATH.exists():
        data = json.loads(REFERENCE_TASKS_PATH.read_text(encoding="utf-8"))
        for fx in data["fixtures"]:
            if fx.get("condition") == "drift":
                continue  # drift fixtures are not part of the reference distribution
            vocab |= set(stemmed_tokens(fx["input"]["task"]))
            lengths.append(len(tokenize(fx["input"]["task"])))
    if len(lengths) < 2:
        lengths = [12, 20, 28]
    return {
        "vocabulary": vocab,
        "length_mean": statistics.mean(lengths),
        "length_std": max(statistics.pstdev(lengths), 1.0),
        "reference_size": len(lengths),
    }


class DriftMonitor:
    def __init__(self, threshold: float = 0.45, retrieval_floor: float = 0.2) -> None:
        self.threshold = threshold
        self.retrieval_floor = retrieval_floor

    def assess_input(self, text: str) -> dict[str, Any]:
        ref = reference_profile()
        toks = stemmed_tokens(text)
        oov = [t for t in toks if t not in ref["vocabulary"]]
        oov_rate = len(oov) / len(toks) if toks else 1.0
        length_z = abs(len(tokenize(text)) - ref["length_mean"]) / ref["length_std"]
        non_ascii = sum(1 for ch in text if ord(ch) > 127) / max(len(text), 1)
        score = 0.7 * oov_rate + 0.2 * min(1.0, length_z / 4) + 0.1 * min(1.0, 5 * non_ascii)
        return {
            "method": METHOD,
            "drift_score": round(score, 4),
            "threshold": self.threshold,
            "drift_detected": score >= self.threshold,
            "signals": {
                "oov_rate": round(oov_rate, 4),
                "length_z": round(length_z, 3),
                "non_ascii_ratio": round(non_ascii, 4),
                "oov_examples": oov[:8],
            },
            "reference_size": ref["reference_size"],
        }

    def assess_retrieval(self, max_score: float, research_attempted: bool) -> dict[str, Any]:
        low = research_attempted and max_score < self.retrieval_floor
        return {"max_retrieval_score": round(max_score, 4), "floor": self.retrieval_floor, "low_confidence": low}
