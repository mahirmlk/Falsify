# REST API and SDK contracts

API prefix `/v1`; JSON, UTF-8, UTC ISO timestamps; OpenAPI generated from validated models. Bearer workspace API key for machine use, OIDC session for web. Derive tenant and actor from auth; do not trust client tenant ID. Opaque UUIDs, cursor pagination (`limit` 1–100), structured errors `{code,message,request_id,details}`. 400 invalid syntax, 401 unauthenticated, 403 role forbidden, 404 unknown or cross-tenant resource, 409 version/state/idempotency conflict, 422 validation, 429 quota/rate, 503 transient infrastructure. No secrets or hidden checks in agent-facing responses. Mutating create/start requests use `Idempotency-Key` scoped to tenant/route with canonical body hash. Same payload returns prior response; mismatched body gives 409. Suggested retention 24h minimum; keep experiment uniqueness independently.

| Method/path | Contract |
|---|---|
| POST /agents | create registry entry, name/adapter kind |
| POST /agents/{id}/versions | freeze model config, adapter ref, prompt/config digest, secret reference (not raw key) |
| GET /agents/{id}/versions | list visible immutable revisions |
| GET /environments | list available domain versions |
| POST /scenarios | create draft from typed DSL |
| POST /scenarios/{id}/publish | validate and freeze immutable version |
| GET /scenarios/{id}/versions | author-role scenario and version details |
| POST /experiments | resolve exact versions, validate quota, reserve budget, enqueue; 202 |
| GET /experiments/{id} | status, planned counts, verdict counts, manifest and metrics |
| GET /experiments/{id}/trials | paginated trial summaries and filters |
| GET /trials/{id} | attempt, status, verdict, timings, evidence coverage |
| GET /trials/{id}/events | ordered event sequence with cursor |
| GET /trials/{id}/evidence | authorized redacted predicate results and state diff |
| GET /experiments/{id}/stream | SSE progress with sequence cursor, reconnect and periodic heartbeat; REST fallback |
| POST /experiments/{id}/cancel | idempotently request cancellation; 202 until terminal |
| POST /trials/{id}/replay | mode recorded or reexecute; new replay resource; no real side effects |
| POST /comparisons | two experiment IDs, matched pairing and gate version |
| POST /regression-suites | named immutable set of scenario version references |
| POST /experiments/{id}/exports | JSON/JUnit artifact request, signed scoped download |
| GET /audit | owner/auditor-only event list |
| POST /runner/claim | authenticated customer runner claims assigned scoped trial |
| POST /runner/trials/{id}/events | fenced adapter event submission, schema/sequence validation |
| POST /runtime/trials/{id}/tools/{operation} | short-lived trial token, validated args/key, simulated tool result only |

Example `POST /experiments` (UUID-like names illustrative, actual IDs must resolve):

```json
{"name":"refund-regression","agent_version_ids":["agent-v1","agent-v2"],"scenario_version_ids":["refund-v1"],"seeds":[42,43,44],"limits":{"max_concurrency":4,"max_trial_seconds":120,"max_tool_calls":20,"max_turns":12,"max_provider_cost_usd":"2.00"},"simulator":"scripted-v1"}
```

Return `{id,status:"queued",planned_trials,manifest_digest,created_at}`. Budget is total experiment cap, enforce before new calls using bounded output estimates and reconcile actual usage. Unknown remote provider spending cannot be guaranteed, reject strict-dollar runs with unmetered adapters or mark external cost outside cap with explicit opt-in. No new provider call when remaining budget cannot cover its worst-case configured charge. The sample YAML experiment uses same semantics.

SDK targets `Client.create_experiment`, `get_experiment`, `wait`, `get_trial`, `compare`, `export`, `cancel`, plus typed adapter interfaces. CLI targets `falsify agents register`, `falsify scenarios validate`, `falsify run --file examples/experiment.yaml`, `falsify status <id>`, `falsify compare --baseline <id> --candidate <id>`, `falsify gate <comparison-id>`, `falsify export <id> --format junit`. Support config/env variable authentication, JSON stdout mode, diagnostics stderr, timeout, nonzero exit codes per EVALS. Generate OpenAPI/client tests; SDK uses bounded retries only for safe/idempotent operations. No endpoints above are implemented by this document.
