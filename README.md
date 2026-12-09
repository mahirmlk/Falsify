# Falsify

> Don't trust intelligence. Test it.

**Stateful agent evaluation infrastructure / Evaluation as a Service.** Falsify measures whether an agent actually accomplishes an objective inside a controlled business environment, not merely whether its answer sounds convincing. Given identical initial business state, each agent version attempts a task through the public tool interface; an independent verifier compares the frozen end state and side-effect history. A fluent response is not evidence of success.

## What is implemented

- **Control plane** (FastAPI): workspaces with owner/editor/viewer/auditor roles, email/password sessions (HttpOnly cookie + CSRF) and hashed API keys, agent registry with immutable versions, versioned scenarios (visible vs hidden specs), experiments with admission quotas and immutable manifests, comparisons with a versioned release gate, JSON/JUnit exports via signed download URLs, audit trail.
- **Environments**: commerce (customers, orders, payments, refunds, notifications) and CRM (contacts, cases, tasks) transactional mock domains behind a trial-scoped tool gateway with capability tokens, idempotency ledger, policy decisions and fault injection (before/after-commit timeout, rate limit, unavailable, malformed, stale revision).
- **Evaluation runtime**: durable jobs with leases, fencing epochs and heartbeat renewal; fresh fixture state per trial; scripted user simulator; deterministic reference/no-op/false-success/duplicate-retry/wrong-amount agents plus SSRF-guarded HTTP and opt-in LLM adapters; independent verifier over frozen state (field_equals, row_count, sum_equals, unchanged_except, no_policy_violations).
- **Benchmark**: 60 synthetic scenarios (40 commerce, 20 CRM; 48 development / 12 held-out by sub-family) with golden controls in the test suite.
- **Interfaces**: web dashboard (Next.js), Python SDK and `falsify` CLI with CI gate exit codes (0 pass, 2 fail, 3 insufficient evidence).
- **Deployment**: Docker Compose stack (PostgreSQL, API, worker, web) with Alembic migrations.

Read the contracts in `MVP.md`, `ARCHITECTURE.md`, `ROADMAP.md` and `docs/`. Phase notes with exact verification results live in `docs/progress/`.

## Quickstart

### Compose (recommended)

```bash
docker compose -f infra/compose/docker-compose.yml up --build
```

- Web UI: http://127.0.0.1:3000 — sign up; a workspace with demo agents and the benchmark scenarios is seeded automatically.
- API: http://127.0.0.1:8000/healthz

Launch an experiment from the web UI, or with the CLI:

```bash
pip install falsify-sdk   # or run from this repo: uv run falsify ...
falsify --base-url http://127.0.0.1:8000 --token <api-key> run --file examples/experiment.yaml
falsify --base-url http://127.0.0.1:8000 --token <api-key> status <experiment-id>
```

On Windows PowerShell the same compose command works unchanged. `make dev|down|migrate|test` targets exist for Linux/WSL/macOS shells.

### Local development (no Docker)

```bash
uv sync
uv run pytest tests -q
```

The API defaults to a local SQLite database (`data/falsify.db`) with an embedded worker thread pool; PostgreSQL is used automatically when `FALSIFY_DATABASE_URL` points at it.

## Configuration

Copy `.env.example` to `.env` for local runs. Key settings: `FALSIFY_DATABASE_URL`, `FALSIFY_ENV` (`production` refuses the default signing secret and enables Secure cookies), `FALSIFY_SIGNING_SECRET`, `FALSIFY_WORKER_CONCURRENCY`, `FALSIFY_CORS_ORIGINS`. Provider-backed LLM agents are opt-in via `OPENAI_API_KEY` + `FALSIFY_PROVIDER_MODEL`; the deterministic demo needs no key. See `docs/adr/0001-pilot-auth-and-deployment.md` for the pilot auth/deployment decision.

## Honest limitations

- Pilot trust profile is trusted adapters only (built-in, customer-hosted HTTPS, or customer runner). Uploading and executing arbitrary tenant code is explicitly **not** supported in the MVP.
- No OIDC yet (ADR-0001); no live LLM provider run has been measured in CI — LLM costs are `unknown` unless the provider reports usage and pricing is configured.
- Performance targets in `docs/TEST_PLAN.md` are proposed gates, not measured results. Benchmark scenarios are template-generated synthetic fixtures; results are always measured by running trials, never prefilled.
- Do not put live customer data, real payment credentials, or production systems in scenarios. Brand and trademark availability are unverified.

Falsify is independent of Helion, Orvian and Evolve; integrations are optional adapters, not prerequisites.
