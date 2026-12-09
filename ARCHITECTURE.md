# System architecture

## Architectural decisions

Use a Python modular backend and worker rather than a fleet of microservices. FastAPI/Pydantic for contracts, SQLAlchemy/Alembic/PostgreSQL for persistence and durable leasing, Python asyncio/httpx for adapter I/O, pytest/Hypothesis for testing, Next.js/TypeScript/Tailwind/shadcn for UI, TanStack Query and React Flow for interactive investigations, S3-compatible storage for artifacts, OpenTelemetry for tracing. Use uv and pnpm lockfiles; choose supported versions at implementation time. Local Docker Compose; optional cloud container deployment with managed PostgreSQL and object storage. Go/Rust, Kubernetes Agent Sandbox and distributed schedulers are later options, not mandatory MVP complexity.

```mermaid
flowchart TD
  UI[Web / SDK / CLI] --> API[FastAPI control plane]
  API --> DB[(PostgreSQL: tenant metadata and jobs)]
  DB --> W[Trusted evaluation worker]
  W --> S[Trial coordinator]
  S --> A[Trusted or customer-hosted agent adapter]
  A --> G[Trial-scoped tool gateway]
  S --> U[User simulator]
  G --> F[Fault engine + transactional mock environment]
  F --> E[(Trial state)]
  S --> V[Independent verifier]
  E --> V
  V --> DB
  W --> O[(Object storage: redacted evidence)]
  W --> T[OTel collector]
```

## Boundaries and trust

Control plane handles auth, version registry, admission, scheduling and query APIs. Trusted workers own leases, adapter communication, environment setup, turn loop, terminal state and cleanup. Tool gateway validates per-trial capability tokens, operation schema and allowed entities, then applies faults and business logic. Trial state is authoritative; agent adapters never receive direct database access. Verifier reads an immutable snapshot plus operation ledger using a separate credential. Simulator sees only task-visible facts and user role; hidden assertions live separately. Artifact store uses private keys and authorized access, not shared public URLs. All model requests pass through a metered adapter/gateway where supported; for external agents, token/cost coverage is reported as unknown unless authenticated measurements exist. Agents are not assumed honest.

MVP trust profiles: (1) local developer executes reviewed reference adapters and their own code, no multi-tenant isolation claim; (2) hosted pilot runs only reviewed built-in adapters; optional customer-hosted adapter calls require pre-registered HTTPS destination with egress policy, TLS and scoped token, or outbound polling by an authenticated customer runner (preferred to arbitrary callback URLs). No uploading arbitrary code. Later untrusted-code profile requires separate worker nodes, hardened isolation (gVisor or microVM), default-deny networking, workload identity, security review, and specific tests. Ordinary Docker/namespace isolation is not a sufficient hostile tenant boundary.

## Trial lifecycle

`queued -> provisioning -> running -> verifying -> completed`; alternate terminal states `infra_error`, `timed_out`, `cancelled`. Completed has independent verdict `pass`, `fail`, `invalid` (evaluator/fixture defect) or `inconclusive` (insufficient evidence). A timeout is a task failure for reliability if caused by agent behavior; infrastructure timeout is classified separately when attributable. Never guess attribution; uncertain cases remain inconclusive. Experiment status derives from child trials, and may complete with failed trials. No completed trial is silently overwritten.

Admission: resolve immutable revisions, create manifest and planned trials transactionally, reserve worst-case budget, enqueue. Worker acquires job with `FOR UPDATE SKIP LOCKED` plus lease expiry and incremented fencing epoch. Renew heartbeats; all state changes compare current epoch. Reaper marks abandoned attempt infra_error, permits bounded fresh attempt only if policy/budget permits. A trial's new attempt uses a fresh namespace, new capability token, same scenario seed; old attempts remain visible. Never resume uncertain writes by blindly repeating them. Cancel sets a durable flag; revoke gateway token, terminate adapter if possible, freeze state, release resources. Worker enforces wall time, tool-call, turn, payload and provider limits; remote adapter cancellation is best-effort but revoked tools prevent further environment mutations. Persist event sequence with uniqueness and server timestamps. Freeze only after active tool transaction finishes or rolls back. Publish summary with idempotent finalization; artifact writes stage then publish verified manifest hashes; janitor handles orphans.

## Reproducibility and scaling

Manifest pins environment/schema/fixture/checker digest, scenario digest, adapter revision, model identifier, prompt/config hash, simulator/fault configuration, seed, limits and software versions. Seeds make fixtures/fault schedule deterministic, not model outputs. `recorded` replay consumes recorded tool responses for inspection without live side effects; `reexecute` runs a new attempt from initial state, not a guarantee of identical outputs. Use paired seeds for comparisons. Concurrency cap per tenant and globally; round-robin eligible tenants or weighted scheduling; no starvation. Queue visibility, age, lease churn and resource usage are metrics. Load-test before adding specialized queue or analytics storage. Keep traces compact, large payloads compressed in object storage; index summaries in Postgres. Paginate APIs and use bounded SSE updates. Use DB connection pooling and bounded worker semaphore. Do not introduce cache until measured need.

## Proposed monorepo

```
apps/web/                  Next.js product UI
services/api/              auth, routes, registry, scheduling, OpenAPI
services/worker/           lease runner, orchestration, cleanup
packages/falsify-core/      domain contracts, state machine, deterministic DSL
packages/falsify-envs/      commerce, CRM, tool gateway, fixtures, faults
packages/falsify-evals/     verifier, reducers, metrics, comparison, gates
packages/falsify-sdk/       Python adapter protocol, client, CLI
packages/ui/                reusable visual components (only if needed)
benchmarks/                authored scenarios, control agents, manifests
infra/                     compose, Terraform, optional k8s profile
migrations/                Alembic migrations
tests/                     unit, integration, e2e, isolation, load
examples/                  working integration examples
docs/adr/                  decision records
```

Use explicit package interfaces; no circular dependency between worker, environment and verifier. Core contains contracts, not provider-specific logic. A transaction-backed outbox is optional if async event publication needs it; no dual-write assumption. Store money as integer minor units, timestamps UTC, identifiers opaque UUIDs. Use monotonic clock for measured durations.
