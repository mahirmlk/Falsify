# Frontend and product experience

Build a restrained developer infrastructure interface, not a chatbot landing page. Next.js, TypeScript, Tailwind, shadcn/ui, TanStack Query, React Flow and a chart library; responsive dark/light theme, keyboard navigation, readable color contrast, reduced motion. Never use animation to imply progress when server state is unknown. All numbers come from actual backend responses. Synthetic demo is labeled. Every page has loading, empty, error, unauthorized and cancellation states. Tenant selector must reset cached data; query keys include tenant scope. Do not expose hidden verifier expectations in runtime/agent views.

| Page | Required interaction |
|---|---|
| Overview | Verified completion, coverage, policy failures, spend and p95; time filter, drill-down; unknown shown as unknown |
| Agents | Register adapter, config revision diff, capability and metering coverage, connection test, archive |
| Environments | Catalog of commerce/CRM, tools, fixture versions, supported faults; read-only preview |
| Scenarios | Typed form/YAML editor, schema validation with field errors, visible/hidden tabs, publish immutable version, clone regression |
| Experiments | Select versions/seeds/scenario filters, estimate trial count/budget, launch, cancel, track actual queued/running/terminal counts |
| Trial explorer | Filter by domain, fault, verdict and version; trace timeline, selected tool request/result, policy ledger, actual fault markers |
| State diff | Before/after typed record changes, money deltas, unchanged constraints, per-predicate evidence, missing evidence reason |
| Comparison | Paired baseline/candidate bars, per-scenario outcome matrix, confidence interval, latency and cost distributions, regression gate and coverage |
| Regression suites | Select failed scenario version, clone and publish, copy CLI invocation, view CI gate history |
| Settings | Workspace members, API key create/revoke, secret references, quotas, audit and retention controls |

Visual design: use a timeline with distinct actor lanes (user, agent, tool gateway, verifier); graph only observed dependencies rather than inventing causal edges. Expand selected events to show structured JSON with truncation and redaction. State diff groups by table, highlights added/deleted/changed rows and explicitly lists forbidden changes. Display pass/fail/invalid/inconclusive/timed-out/cancelled with text and icon, not color alone. Streaming progress uses SSE cursor; reconnect to server, backfill missing events and fall back to polling. Virtualize large traces and paginate. Use monotonic timing displayed from server, no animated fake traces. Do not stream secrets or answer keys to browser for users without author privileges.

Primary demo flow: select two control agents → run refund scenario (including timeout-after-commit) → view one pass and one fail based on actual evidence → inspect duplicate attempts → compare → create regression suite → copy CI command. Provide short setup docs and seed command. Playwright must exercise the flow with real backend and fixture data. Use charts that show denominators, coverage and uncertainty; avoid leaderboard ranking on incomparable datasets. No fake customer logos or claimed performance improvements.
