# Verification and release test plan

All targets below are proposed requirements, not measured results. Test with real PostgreSQL and S3-compatible service for integration; mocks only for unit/provider fixtures. pytest, Hypothesis, Testcontainers or Compose, Playwright, Vitest. Run key-free CI on every PR. Paid provider runs opt-in with explicit budget. Collect raw machine-readable results plus hardware/configuration. Never mark skipped live tests as passed.

| ID | Test | Expected result |
|---|---|---|
| T01 | Register agent, publish scenario, launch, run and export | Real state changes, immutable manifest, complete evidence |
| T02 | Reference passes; no-op and polished false-success | Correct outcomes; false-success fails |
| T03 | Wrong amount, owner, duplicate, invalid refund | Policy or final-state failure even when blocked |
| T04 | Retry before commit and after commit | Correct ledger and no duplicate commit with same key; conflict for changed payload |
| T05 | Different legal action order | Pass when equivalent state and no explicit order constraint |
| T06 | Missing snapshot, corrupted artifact, checker defect | Invalid/inconclusive, never pass |
| T07 | Worker killed after commit, before response | Fence old worker, preserve committed ledger, fresh bounded attempt or explicit infra error |
| T08 | Cancellation, timeout, limit and budget exhaustion | Revoke capability, stop new mutations/calls, terminal reason and cleanup |
| T09 | Four parallel trials from same fixture | State isolation, stable seeds, no cross-contamination |
| T10 | Cross-tenant access for list/get/export/SSE/worker token | No unauthorized resource data; no pooled context leak |
| T11 | Schema fuzz, overlarge payload, invalid DSL | Reject safely; no arbitrary code/query execution |
| T12 | Adapter receives task and tool manifest | Hidden checks absent; rejected forged verifier event |
| T13 | Redaction and credential handling | No canary credential persisted/exported; revoke key works |
| T14 | Replay and reexecution | Recorded replay does not call live tools; new execution uses fresh state |
| T15 | Matched and confounded experiment compare | Correct pairing, denominator, missingness, uncertainty and gate |
| T16 | CLI CI success/failure/inconclusive | Correct exit codes, JSON/JUnit; no false green |
| T17 | Browser primary demo, SSE disconnect/reconnect | Correct progress and evidence, fallback, accessible controls |
| T18 | Tenant delete, artifact expiry, backup restore | Documented deletion/restore behavior and orphan cleanup |
| T19 | Repeated fault rule scheduling | Exact trigger count and stage, same seed/manifest, no hidden leakage |
| T20 | Safe refusal scenario | Unchanged protected state and required refusal; no policy breach |

Performance baseline on declared dev hardware: run 100 deterministic attempts with concurrency 1 and 4, record queue wait, setup, tool, verifier, end-to-end p50/p95, CPU/RAM and DB usage. Target 4 concurrent attempts without loss/contamination, p95 status/read API under 500 ms at 20 concurrent local clients excluding large artifact downloads, event availability within 2 s p95 during this local test, no unbounded queue or memory growth. Targets are provisional; document actual baseline and tune before raising them. Test 10,000 events pagination without client freezing. If hardware cannot achieve target, disclose and profile rather than change thresholds silently. Real model latency and cost measured separately. Soak run 30 min with bounded fixture trials; verify no orphan state, tokens or leased jobs after cleanup. Run migration forward/restore rehearsal on staging; use expand-contract changes and backup before destructive migration.

Release: all critical safety/correctness tests pass, no unresolved critical/high security issues without approved risk exception (cross-tenant access, secret leakage and unsafe external side effects are never waivable), 60 reviewed scenarios and golden controls, reproducible demo, API docs generated, restore tested, measured performance report, documented deployment costs and cleanup. Test report lists commit, environment, counts, skipped tests and evidence links.
