"""Pure KPI calculations (unit-tested independently of the harness)."""
from __future__ import annotations

import math
from typing import Any, Iterable


def rate(values: Iterable[bool]) -> float | None:
    vals = list(values)
    return round(sum(1 for v in vals if v) / len(vals), 4) if vals else None


def percentile(values: Iterable[float], pct: float) -> float | None:
    """Nearest-rank percentile (pct in 0..100)."""
    vals = sorted(values)
    if not vals:
        return None
    rank = max(1, math.ceil(pct / 100 * len(vals)))
    return vals[rank - 1]


def relative_target(candidate: float | None, baseline: float | None, resource_improvement: float | None,
                    margin_pp: float = 0.03, parity_pp: float = 0.01, resource_gain: float = 0.20) -> dict[str, Any]:
    """Charter rule for KPI-1 / KPI-2:
    PASS if candidate >= baseline + 3 pp, OR |candidate - baseline| <= 1 pp while the primary
    resource KPI improves by >= 20 %."""
    if candidate is None or baseline is None:
        return {"status": "NOT MEASURED", "rule": "insufficient data"}
    delta = round(candidate - baseline, 4)
    if delta >= margin_pp - 1e-9:
        return {"status": "PASS", "rule": f"candidate >= baseline + {margin_pp*100:.0f} pp", "delta_pp": round(delta * 100, 2)}
    parity = abs(delta) <= parity_pp + 1e-9
    gain_ok = resource_improvement is not None and resource_improvement >= resource_gain - 1e-9
    if parity and gain_ok:
        return {"status": "PASS", "rule": "parity within 1 pp and resource KPI improved >= 20%", "delta_pp": round(delta * 100, 2)}
    reason = []
    if baseline >= 1 - margin_pp + 1e-9:
        reason.append(f"baseline already {baseline*100:.1f}% so +{margin_pp*100:.0f} pp is impossible (ceiling)")
    if parity and not gain_ok:
        reason.append("parity reached but primary resource KPI did not improve by 20%")
    if not parity:
        reason.append(f"difference {delta*100:+.2f} pp")
    return {"status": "NOT MET", "rule": "; ".join(reason), "delta_pp": round(delta * 100, 2)}


def completeness_target(overall: float | None, critical: float | None) -> dict[str, Any]:
    """KPI-3: >= 95% overall and 100% for safety/compliance-critical items."""
    if overall is None:
        return {"status": "NOT MEASURED"}
    ok = overall >= 0.95 and (critical is None or critical >= 1.0)
    return {"status": "PASS" if ok else "NOT MET",
            "rule": ">= 95% overall and 100% for safety-critical items"}


def retention(candidate_by_condition: dict[str, float | None], baseline_by_condition: dict[str, float | None],
              threshold: float = 0.95) -> dict[str, Any]:
    """KPI-4: candidate / baseline success per mandatory condition; worst condition must be >= 95%."""
    per = {}
    for cond, base in baseline_by_condition.items():
        cand = candidate_by_condition.get(cond)
        if cand is None or base is None:
            per[cond] = {"ratio": None, "note": "not measured"}
        elif base == 0:
            per[cond] = {"ratio": None if cand == 0 else float("inf"),
                         "note": "baseline 0% - ratio undefined; candidate >= baseline" if cand >= 0 else ""}
        else:
            per[cond] = {"ratio": round(cand / base, 4)}
    finite = [v["ratio"] for v in per.values() if v["ratio"] is not None and v["ratio"] != float("inf")]
    undefined_ok = all(v["ratio"] is not None or "candidate >= baseline" in v.get("note", "")
                       for v in per.values())
    worst = min(finite) if finite else None
    status = "PASS" if (worst is None or worst >= threshold) and undefined_ok and per else "NOT MET"
    return {"status": status, "worst_ratio": worst, "per_condition": {
        k: {**v, "ratio": ("inf" if v["ratio"] == float("inf") else v["ratio"])} for k, v in per.items()},
        "rule": f"candidate/baseline >= {threshold} in every mandatory condition"}


def latency_target(candidate_p95: float | None, baseline_p95: float | None, quality_ok: bool,
                   max_ratio: float = 0.80) -> dict[str, Any]:
    """KPI-6: candidate p95 <= 0.80 x baseline p95 at equal or better functional quality."""
    if not candidate_p95 or not baseline_p95:
        return {"status": "NOT MEASURED"}
    ratio = round(candidate_p95 / baseline_p95, 4)
    ok = ratio <= max_ratio and quality_ok
    return {"status": "PASS" if ok else "NOT MET", "ratio": ratio,
            "rule": f"candidate p95 <= {max_ratio} x baseline p95 with quality >= baseline"}


def expected_calibration_error(confidences: list[float], correct: list[bool], bins: int = 10) -> float | None:
    """Standard ECE. Provided for future providers that emit confidence; the deterministic
    provider emits none, so KPI-5 is reported as N/A."""
    if not confidences or len(confidences) != len(correct):
        return None
    total = len(confidences)
    ece = 0.0
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        idx = [i for i, c in enumerate(confidences) if (lo < c <= hi) or (b == 0 and c == 0)]
        if not idx:
            continue
        acc = sum(1 for i in idx if correct[i]) / len(idx)
        conf = sum(confidences[i] for i in idx) / len(idx)
        ece += len(idx) / total * abs(acc - conf)
    return round(ece, 4)
