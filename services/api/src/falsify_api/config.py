from __future__ import annotations

import os


class Settings:
    def __init__(self):
        self.embedded_worker = os.environ.get("FALSIFY_EMBEDDED_WORKER", "1") not in ("0", "false", "no")
        self.artifact_dir = os.environ.get("FALSIFY_ARTIFACT_DIR", "data/artifacts")
        self.session_ttl_days = int(os.environ.get("FALSIFY_SESSION_TTL_DAYS", "7"))
        # Download-token signing secret. Override in every real deployment.
        self.signing_secret = os.environ.get("FALSIFY_SIGNING_SECRET", "dev-only-change-me")
        self.benchmark_dir = os.environ.get("FALSIFY_BENCHMARK_DIR", "benchmarks/scenarios")
        self.max_active_trials_per_tenant = int(os.environ.get("FALSIFY_MAX_ACTIVE_TRIALS", "500"))
