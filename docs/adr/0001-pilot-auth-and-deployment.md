# ADR-0001: Pilot authentication and deployment target

Status: Accepted (product owner decision, recorded during P05–P07 build)

## Context

`docs/SECURITY.md` describes a hosted pilot with OIDC browser login, and
`docs/DEPLOYMENT.md` describes an AWS ECS/RDS/S3 pilot. The implemented
control plane uses email/password sessions plus hashed workspace API keys,
and the local stack runs on SQLite or PostgreSQL via SQLAlchemy. Shipping a
credible production-ready build required choosing what "production" commits
to now; OIDC and AWS both need owner-provided external systems (an identity
provider, a cloud account) that cannot be invented or faked.

## Decision

1. **Authentication**: email/password sessions (HttpOnly cookie + CSRF
   double-submit) and scoped workspace API keys, with role checks
   (owner/editor/viewer/auditor). Production mode requires a unique
   `FALSIFY_SIGNING_SECRET` and sets `Secure` cookies; auth endpoints are
   rate-limited per client identity.
2. **Deployment**: Docker Compose with PostgreSQL 16, API, worker and web
   services (`infra/compose/docker-compose.yml`). Schema is created by
   Alembic migrations (`migrations/`), not `create_all`, in this profile.
   SQLite remains the local development database only.
3. **Cloud profile deferred**: AWS/Terraform (per DEPLOYMENT.md) is a later,
   separately gated step requiring account access and region choices. This
   ADR records the compose-first decision so the Terraform layout is not
   started speculatively.
4. **LLM agents**: opt-in only. The OpenAI-compatible adapter reports
   provider token usage into the usage ledger and honours a configured
   dollar cap when pricing is configured; deterministic agents remain the
   tested default path. No live provider run is claimed without credentials.

## Consequences

- OIDC must be added before any hosted multi-tenant launch; until then the
  supported production profile is a trusted, operator-controlled deployment
  (single organisation pilot), not public SaaS.
- Cross-tenant isolation still rests on tenant-qualified queries and tests,
  not on database RLS (PostgreSQL RLS from DATA_MODEL.md is not enabled by
  the current models; adding it is follow-up work).
- Artifact storage in compose uses a shared volume; S3 is supported when
  `FALSIFY_ARTIFACT_S3_BUCKET` and boto3 are configured, and is required
  before scaling the worker beyond one host.
