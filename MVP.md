# Falsify — MVP and product requirements

## Product thesis

AI evaluation should be a controlled experiment over an agent, task, environment and policy. Given identical initial business state, each agent version attempts the task using the public environment interface. Falsify compares independently verified end states and side-effect histories. Alternative valid execution sequences must be accepted. A fluent response is not evidence of success.

Buyers: AI platform teams, agent developers, vertical SaaS vendors and enterprise quality teams. Initial wedge: transactional customer-service/operations agents using APIs. Buyer pain: costly regressions after prompt/model/tool changes, misleading textual scores, unrepeatable failures and unsafe side effects. Product delivery: dashboard plus programmatic evaluation API, Python SDK and CI gate. Pricing hypothesis: per attempted trial plus resource consumption, BYOK or transparent model pass-through, and private environments; no live payment integration required. Validate with pilot users before committing to price.

## Scope and functional requirements

| ID | P0 requirement | Acceptance |
|---|---|---|
| M01 | Workspaces, roles, agent registry and immutable agent revisions | Two tenants cannot list, retrieve or mutate one another's resources; revision freezes config and adapter identity |
| M02 | Versioned environments and scenario packs | Import validated fixture, schema, policies and hidden checks; reject invalid references; publish immutable digests |
| M03 | Trusted adapter SDK | Reference Python agent and HTTP adapter exercise real tools; adapter API is model/framework neutral |
| M04 | Durable evaluation runs | Queue trials, lease worker, enforce budgets, cancel, retry setup, recover expired lease, never mark missing evidence as pass |
| M05 | Stateful transactional mock APIs | Commerce domain plus small CRM domain; read/write actual trial state, enforce ownership and idempotency |
| M06 | Deterministic and optional LLM user simulation | Scripted user supports clarification, refusal and bounded turns; LLM user cannot see hidden answer keys |
| M07 | Fault injection | Reproducible faults before and after commits; stable seeds; logs include actual triggered faults |
| M08 | Independent outcome verification | Evaluate exact state, mandatory invariants and side effects; classify failure and unavailable evidence separately |
| M09 | Experiments and comparison | Baseline/candidate run same scenario versions, seeds and trial counts; report uncertainty and failures |
| M10 | Trace, replay, regression | Inspect transcript, events, tool outputs, state diff and predicate evidence; replay recorded responses in a fresh environment; clone failing scenario into immutable regression version |
| M11 | CLI/SDK and CI gate | Run, poll, export JSON/JUnit and return nonzero for failed/insufficient gates |
| M12 | Security, observability, lifecycle | Scoped credentials, no real business side effects, quota checks, audit, resource cleanup, redacted logs |

P1 after P0: custom environment SDK for self-hosted customers, stronger sandbox provider, TypeScript client, public benchmark adapters, optional LLM judge for communication, advanced scenario builder. P2: safe managed untrusted-code hosting, multi-agent evaluation, voice evaluation, automated failure search and training feedback. These are not prerequisites for MVP release.

## Flagship demo

- Commerce fixture: synthetic customers, orders, captured payments, return requests, refund ledger and notification outbox. Scenario asks for a partial refund of an eligible order. Compare a reference agent, a buggy duplicate-retry agent and a real model-backed adapter (optional paid run).
- CRM fixture: contacts, ownership, cases, assignments and follow-up tasks. Verify case resolution and permitted side effects without cross-account changes.
- Deliberately inject timeout-before-commit, timeout-after-commit, rate limit, malformed response, stale revision and irrelevant/untrusted tool text. Show how agents recover or fail. Demonstrate a polished false-success response with zero refund, and a duplicate refund attempt even when the mock API blocks it.
- Compare baseline and candidate across 60 curated scenarios (40 commerce, 20 CRM) including clean, fault and policy-boundary cases; report actual measured results, not preset improvements. Start with 12 scenarios then expand. Use 3 repeated trials for the full reference benchmark; run a small deterministic smoke suite by default.
- Export one failed scenario as regression, fix the reference agent, rerun, and demonstrate CI pass only when gates are met. Show exact evidence per check and environment diff.

## MVP UX

Dashboard, agent registry, environment catalog, scenario detail/editor, experiment launcher, live run timeline, trial investigation, baseline/candidate comparison, regression suite, developer settings and audit. Detailed UX is in `docs/FRONTEND.md`. Build a developer-first desktop web application; keyboard-accessible mobile views can be compact.

## MVP release criteria

All P0 requirements exercised by automated integration tests. 60 reviewed synthetic tasks with licensed/owned fixture data; deterministic reference controls and expected failure controls; no false pass in golden cases; zero demonstrated cross-tenant access and real-world side effects in release tests; budget and cancellation enforced; all experiments exportable. Locally demonstrate 4 concurrent trials without cross-contamination on stated hardware. Hosted pilot accepts only trusted or customer-hosted adapters through defined contracts; no arbitrary hosted executable code. Actual performance and provider quality results remain to be measured.
