# Falsify developer targets (Linux/WSL/macOS). On Windows PowerShell use the
# docker compose commands in README.md directly; targets map 1:1.
COMPOSE := docker compose -f infra/compose/docker-compose.yml

.PHONY: dev dev83 down build migrate seed demo test web-build clean-demo

## dev: build and start the full local stack (Postgres, API, worker, web)
dev: build
	$(COMPOSE) up -d
	@echo "Web: http://127.0.0.1:3000  API: http://127.0.0.1:8000/healthz"

build:
	$(COMPOSE) build

## down: stop the stack (data volumes are kept)
down:
	$(COMPOSE) down

## migrate: apply Alembic migrations to the compose database
migrate:
	$(COMPOSE) run --rm migrate

## demo: start the stack; sign up in the web UI (demo agents/scenarios seed
## automatically for a new workspace), then launch an experiment from the UI
## or the CLI example in examples/experiment.yaml.
demo: dev

## seed: print how seeding works (it happens on workspace signup, and can be
## re-run per workspace from Settings -> "Seed demo agents...")
seed:
	@echo "Seeding runs automatically on signup. To re-seed an existing"
	@echo "workspace, open Settings in the web UI and use the seed button."

## test: backend test suite (uses the local .venv; run 'uv sync' first)
test:
	uv run pytest tests -q

## web-build: production frontend build check
web-build:
	cd apps/web && pnpm install --frozen-lockfile && pnpm build

## clean-demo: DESTRUCTIVE - removes compose volumes (Postgres data + artifacts)
clean-demo:
	@echo "This deletes all local Falsify data in compose volumes."
	@printf "Type 'yes' to continue: "; read ans; [ "$$ans" = "yes" ] || exit 1
	$(COMPOSE) down -v
