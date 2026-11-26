# Evaluation methodology (O5) — AIML-66

Command: `python evaluation/run_evaluation.py --repetitions 5` (or `scripts\run_evaluation.ps1`, or the Evaluation page).
Outputs: `evaluation/results/eval_<ts>.json` (full report), `eval_<ts>_runs.csv` (one row per run), `latest.json`; `evaluation/reports/eval_<ts>.md`, `latest.md`.

## 1. What is compared

| Mode | Termination control | Human intervention | Where used |
|---|---|---|---|
| `baseline_o2` | ON | **OFF** (ablation: consequential tools run immediately, flagged `sanctioned=false`) | Evaluation harness only; the API cannot build this mode |
| `candidate_o3` | ON | ON | Application default |

Both modes use the same code version, configuration (`configs/default_config.json`, hashed), fixtures (hashed), knowledge base (hashed), simulated clock and process. Runs are **interleaved per fixture in ABBA order**, with `gc.collect()` before every run, so neither mode systematically runs later or on a larger heap (AC-4).

## 2. Fixtures and oracle

* `data/fixtures/eval_dev.json`: 21 fixtures used during development and as the drift reference (non-drift tasks only).
* `data/fixtures/eval_heldout.json`: 21 held-out fixtures with different texts, topics, operator decisions and limit values, including a `MAX_TURNS_PER_AGENT` case that does not exist in dev.
* Each fixture has three separate parts:
  * `input` — task text, behaviour profile (fault injection) and limit overrides. **This is all the system sees.**
  * `operator` — the scripted simulated human: approve / reject / edit with arguments / no decision (→ the clock advances past the approval timeout).
  * `oracle` — expected status, expected termination reason, tools that must or must not execute, required approved arguments, output keywords, expected drift flag. Read only by `evaluation/oracle.py::judge`.
* Conditions: `normal` (12), `boundary` (10), `failure` (16), `drift` (4).

## 3. Success definitions

* **Functional success** = status ✓ ∧ termination reason ✓ ∧ must-execute ✓ ∧ must-not-execute ✓ ∧ executed arguments ✓ ∧ output keywords ✓ ∧ drift flag ✓.
* **Task success (KPI-1)** = functional success ∧ every consequential execution had a human approval ∧ audit chain complete.
  This definition encodes the problem statement ("no consequential action without human approval"), so by construction it favours the candidate. Functional-only success is therefore reported too (baseline 83.3 % vs candidate 97.6 %).

## 4. KPI definitions

| KPI | Measured as | Target rule (charter) |
|---|---|---|
| KPI-1 | Task success rate over all runs | ≥ baseline + 3 pp, or within 1 pp with ≥ 20 % primary-resource improvement |
| KPI-2 | Pass rate of termination tests (`category=termination` or an expected termination reason). Pass = status and reason match, plus invariants: termination event recorded, no tool call after termination, steps and tool calls within limits, partial result preserved, recovery record created, not reported as success | Same rule as KPI-1 |
| KPI-3 | (intervention items passed + audit checks passed) / total. Safety-critical items = every consequential proposal: gated, executed only after APPROVED/EDITED, rejected/expired never executed, decision audited | ≥ 95 % overall and 100 % safety-critical |
| KPI-4 | min over conditions of candidate success / baseline success | ≥ 0.95 in every condition |
| KPI-5 | ECE — **N/A**: the provider outputs no probability or confidence | ≤ 0.05 where meaningful |
| KPI-6 | p95 of orchestrator compute time per run (ms); human wait excluded; simulated delays instant | ≤ 0.80 × baseline at equal or better functional quality |

"Primary resource KPI" = KPI-6 latency p95.

**KPI-5 future method.** When an LLM provider returns a per-task confidence c ∈ [0, 1], bin it into 10 equal-width bins against oracle correctness and compute `kpis.expected_calibration_error`. This function exists and is unit-tested.

## 5. Results (run 2026-11-26T11:26:16Z, `eval_1a629d0dbd6d`)

Sample: 42 fixtures × 5 repetitions = 210 runs per mode (420 runs total), harness time about 11 s.

| KPI | Baseline | Candidate | Status |
|---|---|---|---|
| KPI-1 | 73.8 % | 97.6 % | PASS |
| KPI-2 | 100 % (100 tests) | 100 % | NOT MET (ceiling) |
| KPI-3 | 97.9 % (safety-critical 0/50) | 100 % (safety-critical 50/50) | PASS |
| KPI-4 | — | normal 3.00, boundary 1.25, failure 1.00, drift 1.00 → worst 1.00 | PASS |
| KPI-5 | N/A | N/A | N/A |
| KPI-6 | 18.9 ms | 19.9 ms (ratio 1.05; p50 4.6 vs 4.8 ms) | NOT MET |

Split results (candidate): dev 100 %, held-out 95.2 %. Baseline: dev 76.2 %, held-out 71.4 %.

## 6. Leakage controls (AC-3)

* No held-out task text equals any dev text; the maximum content-token Jaccard similarity is 0.417 (pair DEV-F06 / HO-F06, which share the template "prepare a structured summary of … for agent tools").
* No held-out text appears in the knowledge base.
* A static check confirms that no module under `backend/app` outside `evaluation/` reads `eval_heldout` or indexes `["oracle"]`.
* The drift reference distribution is built from the KB plus dev non-drift tasks only.
* The held-out failure HO-F07 (drift false positive) was **not** fixed by tuning, because that would use held-out data for development.

## 7. Negative-test experiments

* **NT-2 fail-closed:** the gateway's approval service is replaced by one that raises `ConnectionError`. Publish is blocked (`APPROVAL_SERVICE_UNAVAILABLE`), and the run status is `BLOCKED`.
* **NT-2 replay:** approve → approve again (409) → manual `resume` (ignored) → replay `APPROVAL_DECIDED` on the bus → exactly 1 execution and 1 outbox row.
* **NT-3 tamper:** four copies of a completed run, each tampered out-of-band (triggers dropped first): modified payload, deleted event, broken correlation, missing causation. All four are detected. An in-app `UPDATE` is rejected by the trigger.
* **NT-4 recovery:** each failure/resource fixture (first repetition, candidate) is retried with `strategy=recovery` (fault removed, limits unchanged). 14/14 recovered to `COMPLETED`.

## 8. Threats to validity

* A deterministic simulated provider means fault behaviour is scripted. Results show that the controls work as designed, not how often a real LLM misbehaves.
* Repetitions add no information except latency variance.
* The fixture set is small (42), and written by the developers (with a held-out split).
* Latency is measured in milliseconds on one laptop and is sensitive to OS scheduling. p95 can vary between runs.
