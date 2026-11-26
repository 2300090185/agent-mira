"""Command-line entry point for the evaluation harness.

    python evaluation/run_evaluation.py --repetitions 5 [--record-db data/aiml66.db]

Writes evaluation/results/eval_<timestamp>.json, *_runs.csv, latest.json and
evaluation/reports/eval_<timestamp>.md, latest.md.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("AIML66_NO_AUTO_APP", "1")

from app.config import DEFAULT_DB_PATH  # noqa: E402
from app.evaluation.harness import record_evaluation, run_evaluation  # noqa: E402
from app.persistence.db import Database  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="AIML-66 O2 vs O3 evaluation harness")
    parser.add_argument("--repetitions", type=int, default=5)
    parser.add_argument("--record-db", default=str(DEFAULT_DB_PATH),
                        help="also record the summary in this database so the dashboard shows it ('' to skip)")
    args = parser.parse_args()
    report = run_evaluation(repetitions=args.repetitions)
    if args.record_db:
        record_evaluation(Database(args.record_db), report)
    k = report["kpis"]
    print(f"Evaluation {report['evaluation_id']} - {report['method']['sample']}")
    for key, v in k.items():
        base = v.get("baseline", v.get("baseline_ms"))
        cand = v.get("candidate", v.get("candidate_ms"))
        print(f"  {key:6s} {v['name']:42s} baseline={base!s:>8} candidate={cand!s:>8}  {v['status']}")
    for key, v in report["negative_tests"].items():
        print(f"  {key:6s} {v['name']:42s} {'PASS' if v['pass'] else 'FAIL'}")
    for key, v in report["acceptance"].items():
        print(f"  {key:6s} {v['name']:42s} {'PASS' if v['pass'] else 'FAIL'}")
    print("Artifacts:", report["artifacts"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
