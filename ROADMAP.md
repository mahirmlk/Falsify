# Implementation roadmap and gates

Implement sequentially, with independent branches and actual test evidence. Each phase is a deliverable, not a date promise. Keep phase notes (`docs/progress/Pxx.md`) with commit, changed files, commands, actual results, limitations and ADRs.

| Phase | Build | Exit criteria |
|---|---|---|
| P01 Foundation | Monorepo, Compose, CI, contracts, tenant auth, migrations, scoped API | Local boot, two-tenant negative tests, generated OpenAPI, smoke CI |
| P02 Stateful environment | Commerce and CRM fixtures, transactional tools, gateway, fault engine, declarative scenario validation | At least 12 scenarios (8 commerce, 4 CRM); fresh state, idempotency, after-commit timeout and policy tests |
| P03 Evaluation runtime | Registry, adapter protocol, scripted simulator, worker leases/fencing, caps, cancellation, verifier, artifact persistence | End-to-end oracle/no-op/duplicate controls; crash recovery, missing evidence tests, 4 parallel trials |
| P04 Experiments and developer interfaces | SDK/CLI, matched comparison, confidence/coverage metrics, gates, regression export and CI example | Key-free experiment runs, correct gate exit codes and JSON/JUnit; recorded replay and fresh reexecution distinguished |
| P05 Product frontend | Dashboard, scenario editor, agent registry, launch, live events, evidence, comparison, settings | Real backend Playwright journey and reconnection; no mocked production metrics |
| P06 Hardening and benchmark | 60 reviewed synthetic scenarios, held-out families, optional real provider adapter, security, load and cost metrics | Golden controls match expected verdicts; all mandatory negative tests; actual benchmark and test report |
| P07 Deployment and pilot | Terraform, staging/pilot, telemetry, backups, release documentation, demo | Clean environment deploy + restore + teardown rehearsal; explicit limits and cost assumptions; pilot checklist |

## After MVP (separate decisions)

1. Import public benchmark packs with upstream scorer/version preservation; custom self-hosted environment SDK and TypeScript client.
2. Add hardened execution provider (gVisor/microVM), audited untrusted-code workflow only after isolation proof.
3. Failure discovery and minimization (property-based and generated scenarios) as optional module, not replacement for curated fixtures.
4. Multi-agent and voice evaluation environments, shadow deployment and release gates; integrate existing observability platforms via OTel.
5. Hosted billing, enterprise SSO, private deployments, advanced scheduling if customer evidence warrants. Avoid broad marketplace before product-market fit.

P07 does not mean production ready for all enterprise workloads. Publish a release checklist including implemented scope, test evidence, open issues and deployment restrictions. Do not tie Falsify to Helion; offer integration adapters only after contracts stabilize.
