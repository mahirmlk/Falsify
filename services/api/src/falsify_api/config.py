from __future__ import annotations

import os

_DEV_SIGNING_SECRET = "dev-only-change-me"


class Settings:
    def __init__(self):
        self.env = os.environ.get("FALSIFY_ENV", "development").strip().lower()
        self.is_production = self.env == "production"
        self.embedded_worker = os.environ.get("FALSIFY_EMBEDDED_WORKER", "1") not in ("0", "false", "no")
        self.artifact_dir = os.environ.get("FALSIFY_ARTIFACT_DIR", "data/artifacts")
        self.session_ttl_days = int(os.environ.get("FALSIFY_SESSION_TTL_DAYS", "7"))
        # Download-token signing secret. A production deployment must set its
        # own secret; refuse to boot with the development default there.
        self.signing_secret = os.environ.get("FALSIFY_SIGNING_SECRET", _DEV_SIGNING_SECRET)
        if self.is_production and self.signing_secret == _DEV_SIGNING_SECRET:
            raise RuntimeError(
                "FALSIFY_SIGNING_SECRET must be set to a unique secret when FALSIFY_ENV=production"
            )
        # Secure cookie flag: always in production, otherwise opt-in via env.
        self.secure_cookies = self.is_production or os.environ.get("FALSIFY_SECURE_COOKIES", "") in ("1", "true")
        self.benchmark_dir = os.environ.get("FALSIFY_BENCHMARK_DIR", "benchmarks/scenarios")
        self.max_active_trials_per_tenant = int(os.environ.get("FALSIFY_MAX_ACTIVE_TRIALS", "500"))
        # Auth abuse controls (per process; multi-instance deployments should
        # additionally front the API with an edge rate limiter).
        self.auth_max_attempts = int(os.environ.get("FALSIFY_AUTH_MAX_ATTEMPTS", "10"))
        self.auth_window_seconds = int(os.environ.get("FALSIFY_AUTH_WINDOW_SECONDS", "60"))
        self.worker_concurrency = int(os.environ.get("FALSIFY_WORKER_CONCURRENCY", "4"))
