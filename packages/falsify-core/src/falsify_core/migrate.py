"""Programmatic migration entrypoint: ``python -m falsify_core.migrate``.

Locates the migrations directory via FALSIFY_MIGRATIONS_DIR, falling back to
searching upward from this package (repository layout).
"""

from __future__ import annotations

import os
from pathlib import Path


def migrations_dir() -> Path:
    override = os.environ.get("FALSIFY_MIGRATIONS_DIR", "").strip()
    if override:
        return Path(override)
    here = Path(__file__).resolve()
    for parent in [here.parent, *here.parents[:8]]:
        candidate = parent / "migrations"
        if (candidate / "env.py").exists():
            return candidate
    raise RuntimeError("could not locate migrations directory; set FALSIFY_MIGRATIONS_DIR")


def run_migrations(url: str | None = None) -> None:
    from alembic.config import Config

    from .engine import database_url

    cfg = Config(str(migrations_dir() / "alembic.ini"))
    cfg.set_main_option("script_location", str(migrations_dir()))
    cfg.set_main_option("sqlalchemy.url", url or database_url())
    from alembic import command

    command.upgrade(cfg, "head")


def main() -> None:
    run_migrations()
    print("migrations applied: head")


if __name__ == "__main__":
    main()
