# Falsify

> Don't trust intelligence. Test it.

**Stateful agent evaluation infrastructure / Evaluation as a Service.** Falsify is the original Verity concept under a new brand. It measures whether an agent actually accomplishes an objective inside a controlled business environment, not merely whether its answer sounds convincing.

This repository kit is a greenfield implementation specification, not a working application. All numeric targets are proposed acceptance gates, not results. Falsify is independent of Helion, Orvian and Evolve; integration with them is optional.

## Read in order

| File | Responsibility |
|---|---|
| `AGENTS.md` | Coding-agent rules, implementation discipline, definition of done |
| `MVP.md` | Product scope, flagship demo, functional requirements and non-goals |
| `ARCHITECTURE.md` | System boundaries, runtime lifecycle, technology and repository structure |
| `docs/ENVIRONMENT_SPEC.md` | Stateful mock business environments, scenario DSL, adapters, fault semantics |
| `docs/EVALS.md` | Independent verification, metrics, repeated trials, statistical comparisons |
| `docs/API.md` | Versioned REST, SDK/CLI and CI contracts |
| `docs/DATA_MODEL.md` | Persistence, tenancy, leases, evidence and retention |
| `docs/SECURITY.md` | Threat model, isolation policy, operational controls |
| `docs/FRONTEND.md` | Product UX, pages, visualizations and accessibility |
| `docs/TEST_PLAN.md` | Correctness, failure tests, security, performance and release gates |
| `docs/DEPLOYMENT.md` | Local Windows/WSL2 workflow, cloud deployment, cost, CI/CD and cleanup |
| `ROADMAP.md` | Ordered milestones and implementation exit criteria |
| `docs/REFERENCES.md` | Research foundations and differentiation |
| `examples/refund-scenario.yaml` | Illustrative versioned scenario contract |
| `examples/experiment.yaml` | Illustrative experiment and budget contract |

## First vertical slice

Create a tenant → register a trusted agent adapter → choose the refund scenario → allocate fresh state → execute real tool calls against a simulated shop → verify exact monetary and ownership invariants → show a signed-in user's trace and evidence → export JSON/JUnit. Make that work end to end before adding breadth.

## Quickstart target (to be implemented)

Local development on WSL2 with Docker Compose, Python (uv), Node.js (pnpm), PostgreSQL and MinIO. The implementation must eventually provide `make dev`, `make test`, `make demo`, `make down` and `falsify --help`; commands are requirements, not claims that this kit already runs. Default demo must use fixtures and deterministic agents, with no paid LLM credentials. Real provider experiments are opt-in.

Do not put live customer data, actual payment credentials, or production systems in the demo. Do not market the MVP as secure hosting for arbitrary user-submitted executable code. Brand and trademark availability are unverified.
