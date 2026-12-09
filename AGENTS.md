# Coding agent instructions

## Mission and authority

Build the product defined in `.hidden_docs/MVP.md` (local-only, gitignored) and the contracts in `docs/`. `ARCHITECTURE.md` defines boundaries; detailed contracts take precedence within their domains. When documents conflict, record an ADR and explicitly resolve the conflict before proceeding. Do not broaden scope silently. Do not assume Falsify is an agent builder or a prompt scoring UI.

## Workflow

1. Inspect the repository and current tests. If empty, initialize the monorepo described in the architecture. Inventory existing implementation before modifying any code.
2. Work in phase-specific branches (`feat/p01-foundation`, etc.). Small coherent commits; keep branches after merge unless the owner directs otherwise. No force-push or unrelated history rewrite. Never overwrite user work.
3. Establish acceptance tests before implementing a phase. Implement a thin vertical slice, run it locally, then extend. Use actual integration tests and record exact commands and outcomes in phase notes. A missing provider key is not a passing live test.
4. Validate APIs, schemas, migration compatibility, tenancy, negative cases and teardown. Keep OpenAPI and generated clients synchronized. Pin tested dependencies and images; use lockfiles. Do not invent dependency versions or nonexistent SDK APIs.
5. Update README, ADRs, threat model, API and changelog with actual implemented behavior. Remove dead code and obsolete references to Verity, except explanatory history. Never claim capabilities that exist only in documentation.

## Hard constraints

- The agent under test and the user simulator never receive expected results, hidden verifier data or verifier credentials. Tool calls go through a trial-scoped gateway. The verifier is independent and reads frozen authoritative state, not agent claims.
- No arbitrary Python, JavaScript, SQL or `eval()` in uploaded scenarios. Use a typed declarative DSL and an allowlisted expression interpreter. Never execute user-provided container images in the MVP shared service.
- Do not connect simulated actions to real payment, CRM or mail systems. All writes target isolated fixture data. Provider calls are opt-in, budgeted, and redacted.
- Every trial begins from a fresh fixture snapshot. Retries cannot silently duplicate side effects or rerun an uncertain agent action. Treat lost workers and partial artifacts explicitly.
- Never fabricate test results, benchmarks, trace events, model usage or customer data. Separate synthetic fixtures, demo measurements and third-party benchmark results. Report uncertainty and unavailable metrics.
- No dashboard-first implementation. Every displayed metric must come from stored execution/evaluation evidence. Clearly mark example data.
- Do not add Kafka, Ray, Redis, service mesh, vector DB or Kubernetes dependencies to the local MVP unless the owner approves an ADR proving the need. Managed isolation/Kubernetes are separately gated deployment profiles.
- No real production credentials in environments, logs, fixtures, test code or source control. No privileged containers, host mounts or Docker socket exposure to agents.

## Definition of done

A feature is complete only when implementation, negative tests, integration test, documentation, observable errors and migration implications are accounted for. Use lint/typecheck, test suite, secret scan and dependency review. Document remaining limitations and trade-offs. If a phase gate is unmet, do not mark the phase complete or substitute a mock for the real feature. Build the deterministic demo without paid APIs; the same evaluation engine must evaluate real agents through adapters.
