# Risk register — AIML-66

Scale: Likelihood (L) and Impact (I) are rated 1–3. Score = L × I.

| ID | Risk | L | I | Score | Mitigation in this build | Residual / owner action |
|---|---|---|---|---|---|---|
| R1 | Agent loops forever or floods tools | 3 | 3 | 9 | 7 application-enforced limits; repeated-signature detection; circuit breaker | Limits must be tuned per deployment |
| R2 | Consequential action without approval | 2 | 3 | 6 | Gateway routing, fail-closed creation, pending-never-executes, claim-once, risk only raisable | Any signed-in user can decide approvals (no approver-role restriction yet); decisions are attributed to the signed-in account |
| R3 | Approval replay / double execution | 2 | 3 | 6 | Atomic conditional UPDATE + UNIQUE(approval_id) + idempotent resume | — |
| R4 | Audit records modified or deleted | 1 | 3 | 3 | Append-only triggers + SHA-256 chain + verifier | An attacker with file access can rewrite the entire chain; anchoring hashes externally is future work |
| R5 | Secrets leak into logs | 2 | 2 | 4 | Key and pattern redaction before storage; no keys in code | Unusual secret formats may slip through |
| R6 | Out-of-domain input silently accepted | 2 | 2 | 4 | Drift heuristic + retrieval floor → REQUIRES_REVIEW | Heuristic; 2.6 % false positives on non-drift fixtures |
| R7 | Dependency failure stalls the run | 2 | 2 | 4 | Tool timeout, bounded retry, degraded mode, recovery record, retry-as-new-run | Timed-out threads finish in the background (read-only tools only) |
| R8 | Demo machine problems (Python, ports, paths) | 2 | 3 | 6 | Pinned deps, scripts, port flag, short-path guidance, offline frontend | Rehearse on the presentation laptop |
| R9 | Over-claiming results in the viva | 2 | 3 | 6 | Simulated-provider labels everywhere; KPIs only from the harness; NOT MET shown | Follow PRESENTATION_GUIDE §11 |
| R10 | Evaluation bias between modes | 2 | 2 | 4 | Same manifest; ABBA interleaving; gc before each run; functional-only metric reported | Success definition favours the candidate by design (stated) |
| R11 | Held-out leakage | 1 | 3 | 3 | Separate file, overlap check, static code check, no tuning on held-out | — |
| R13 | Account takeover / weak sign-in | 2 | 3 | 6 | PBKDF2 hashes, HttpOnly SameSite cookies, 5-attempt throttle, Google OAuth with PKCE + state, demo accounts hidden from other devices | No MFA or password reset; set AIML66_DEMO_MODE=0 before public use |
| R12 | Settings edited mid-run weaken controls | 1 | 2 | 2 | Per-run settings snapshot; validated config; change log | — |
