# Persistence and lifecycle

PostgreSQL control plane; S3-compatible private object storage for larger evidence. UUID PKs, tenant_id NOT NULL on every tenant resource; compound unique `(tenant_id,id)` and tenant-qualified foreign keys prevent accidental cross-tenant references. RLS with transaction-scoped tenant context and non-bypass application role; worker access uses explicit service policy scoped to assignment; tests must verify no connection pool context leakage. Use migrations, not automatic destructive schema sync.

| Entity | Important attributes and invariants |
|---|---|
| tenants, memberships | user identity, role owner/editor/viewer/auditor, unique tenant-user |
| api_keys | prefix, hash, scopes, expiration, revoked_at; never store plaintext |
| secret_refs | vault/provider reference and tenant ownership, no model credentials in manifests |
| agents, agent_versions | immutable revision, adapter kind, approved endpoint/runner, config hash, model metadata |
| environments, environment_versions | domain, schemas, fixture schema, version digest |
| scenarios, scenario_versions | draft/published, env version, visible spec, separately protected hidden spec, content digest, family/split |
| experiments | status, immutable manifest, requested caps, reservation, actor, cancellation flag |
| trials | experiment, agent version, scenario version, seed, replicate index, aggregate status; unique combination |
| trial_attempts | number, status, verdict, worker lease, fencing epoch, namespace, timestamps, evidence coverage |
| jobs | state, priority, available_at, lease owner/expiry/epoch, retry count; index queued availability and expired leases |
| trial_state | tenant/attempt-scoped domain tables or typed JSON state, revision; never shared mutable fixtures |
| tool_operations | attempt, call_id, operation, idempotency key, request hash, result, commit status; unique attempt/operation/key |
| policy_decisions | attempt, event seq, rule, action, allow/deny, reason |
| events | attempt, sequence, event type, timestamps, trace ID, redacted payload or artifact ref; unique attempt/sequence |
| predicate_results | attempt, predicate ID, expected/actual redacted, verdict, evidence reference; unique attempt/predicate |
| artifacts | object key, checksum, size, media type, owner, state, expiry |
| usage_ledger | experiment/attempt, estimated/reserved/actual, source, model, tokens, amount, currency, coverage |
| comparisons, gate_versions | two manifests, pairing metadata, computed metrics, immutable gate config/result |
| regression_suites, suite_versions | immutable scenario references |
| audit_events | tenant, actor, operation, target, decision, timestamp, request ID; append-only to app role |

Persist authoritative trial state and side-effect ledger atomically; for small environments use typed JSON in a row with row locks plus operation table, migrate to normalized per-domain tables if measured need. Snapshot immutable fixture at provisioning; freeze under lock before final verification, disallow further writes by revoking token and fencing. Append events transactionally for tool commits so crash cannot hide mutation. Large artifacts uploaded under staging keys; final transaction records ready artifact hashes; janitor deletes abandoned staging files. No public bucket. Keep data deletion job status and audit without retaining deleted sensitive content.

Indexes: experiments(tenant_id,created_at DESC), trial summaries(tenant_id,experiment_id,status), events(tenant_id,attempt_id,seq), artifacts(expiry), usage(experiment_id), audit(tenant_id,created_at). Use keyset pagination; measure query plans. Default proposed retention: raw redacted traces/state artifacts 30 days; summaries 180 days; security audit 365 days (subject to customer policy); raw unredacted logging disabled. Tenant deletion cancels runs, revokes keys, removes active data/artifacts and records completion; backup expiry documented. Manifest metadata may outlive deleted trace only if permitted and marked evidence unavailable. Restore rehearsal required.
