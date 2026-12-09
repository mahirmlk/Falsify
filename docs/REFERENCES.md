# Research and product decisions

Checked 2026-12-01. These sources are design references, not claims that Falsify is implemented or that the market is uncontested. Verify licenses and exact upstream commits before importing code or datasets.

- Sierra Research, τ²-bench evaluation documentation: https://github.com/sierra-research/tau2-bench/blob/main/docs/evaluation.md — outcome-based evaluation and alternative valid trajectories motivate independent state checks. Preserve upstream scoring if adding an adapter; Falsify's first-party scenarios use its own explicit criteria.
- τ²-bench domain authoring and simulator: https://github.com/sierra-research/tau2-bench/tree/main/src/tau2/domains — reference for stateful domains and scenario design. Do not copy test data without checking terms.
- τ²-bench repository: https://github.com/sierra-research/tau2-bench — useful external benchmark integration, separate from Falsify's original fixtures.
- Kubernetes Agent Sandbox docs: https://agent-sandbox.sigs.k8s.io/docs/ — optional later runtime lifecycle abstraction, paired with a strong isolation runtime. https://agent-sandbox.sigs.k8s.io/docs/use-cases/gvisor-isolation/ — isolation profile research.
- OpenTelemetry GenAI agent conventions: https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/gen-ai-agent-spans.md — map execution spans to standard vocabulary; pin a revision and handle evolving conventions.
- Docker Testcontainers Python guide: https://docs.docker.com/guides/testcontainers-python-getting-started/ — real dependency integration tests.

Differentiation hypothesis: developer-owned business simulations, independent deterministic side-effect verification, fault injection, matched experiments and release gates as a coherent product. Other products and open-source frameworks already offer evaluation, tracing and simulation features. Validate a narrow transactional-agent use case with users before expanding. Do not claim uniqueness, market dominance or measured superiority based on this design alone.
