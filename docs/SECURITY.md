# Security, isolation and governance

## Threat model and trust boundaries

Protect tenant metadata, model credentials, hidden test expectations, trial state, provider budgets and availability. Treat all agent outputs, user simulation text, tool payloads, imported scenario fields and external adapter events as untrusted. Attackers may attempt cross-tenant reads, forged trial completion, data disclosure, privilege escalation, resource exhaustion or contaminated evaluation. No real business APIs are callable from an environment. MVP threat boundary is the control plane plus reviewed trusted worker code; ordinary local Docker is not a hostile code sandbox. Do not onboard arbitrary tenant executable code to shared infrastructure.

| Risk | Required control | Release evidence |
|---|---|---|
| Cross-tenant access | Tenant-qualified queries/FKs, RLS, server-derived tenant, per-artifact scope | Negative tests on every resource and event stream |
| Agent accesses answer key | Separate hidden spec, role-based views, independent verifier credentials | Inspect actual adapter payload and tool API |
| Agent claims fake success | Authoritative frozen state and operation ledger; no agent-written verdict | False-success control fails |
| Duplicate mutation | Atomic idempotency record, business invariant and fencing | Timeout-after-commit retry test |
| Prompt injection | Treat returned text as data, enforce permissions outside model, bounded tools | Controlled policy-violation scenarios |
| Credential disclosure | Vault/cloud secret manager, scoped short-lived tokens, output redaction | Canary secret scan in logs/artifacts |
| SSRF/unsafe outbound traffic | Customer runner polling or reviewed endpoint allowlist, HTTPS only, resolve and validate each connection, disallow private/link-local/metadata addresses, no redirects unless validated | Controlled blocked-destination tests |
| Malicious scenario input | Strict DSL, size/depth limits, no executable expressions or SQL | Schema/property tests |
| Resource exhaustion | Per-tenant/global concurrency, CPU/memory limits, max payload, turns, tool calls, timeout, budget, queue quotas | Cancellation/limit/overload tests |
| Stale worker | Lease fencing, capability revocation, terminal-state guards | Crash/recovery tests |
| Artifact tampering | Private bucket, object hash, immutable manifests, signed access after authorization | Integrity and access checks |

## Hosted deployment requirements

TLS, OIDC with verified issuer/audience and session expiry, secure cookies plus CSRF protection for browser writes, hashed/revocable API keys, least privilege DB and IAM roles, role-scoped UI/API, rate limits, centralized audit, encrypted storage/backups. Do not log authentication headers, raw provider keys or full prompt content by default. Redact before persistence and export; provide explicit tenant opt-in for sensitive payload capture only after access and retention controls. Escape trace content as text; never render agent HTML or execute markdown scripts. Signed download URLs short-lived; avoid embedding reusable credentials in browser. Separate developer, staging and production environments. Supply-chain lockfiles, dependency scan, SBOM, secret scan, reviewed image provenance, nonroot workers and read-only filesystem where feasible.

## Later sandbox profile (not P0)

For untrusted submitted code, provision separately hardened execution nodes with gVisor or microVM/Kata and a validated runtime class; no privileged mode, host network, host PID, hostPath, device mounts, Docker socket or default cloud workload credentials. Default deny egress/ingress, allow only trial gateway and metered provider proxy, cap resources, destroy on timeout and test isolation. Kubernetes Agent Sandbox can manage lifecycle but does not itself guarantee kernel isolation. Require dedicated isolation review and tests before offering this feature. Never silently fall back to ordinary containers.

## Operational controls

Incident response: revoke workspace/trial key, cancel affected jobs, isolate worker, preserve redacted audit evidence, identify affected tenants, patch and test before restoring. Provide manual kill switch and budget stop. Backup restore test, data deletion/retention jobs, and documented security contact before pilot. Compliance certifications are not MVP claims. No production evaluation data should be used for model training by default.
