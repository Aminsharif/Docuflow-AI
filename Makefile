# DocuFlow AI — developer commands
#
# GNU Make is optional on Windows. Run the underlying uv/npm/docker commands
# directly if Make is unavailable. See docs/deployment/LOCAL_DEVELOPMENT.md.
#
# Usage: make help

SHELL := /bin/sh

COMPOSE ?= docker compose
COMPOSE_FILE ?= docker-compose.yml
COMPOSE_ENV_FILE ?= .env.compose
COMPOSE_CMD = $(COMPOSE) -f $(COMPOSE_FILE) --env-file $(COMPOSE_ENV_FILE)

API_DIR := apps/api
WEB_DIR := apps/web

.PHONY: help install dev compose-config down logs migrate-docker check-compose-env \
        dev-api dev-web dev-worker migrate migration openapi eval test test-api test-web \
        e2e e2e-install audit lint format typecheck db-up db-down clean

help: ## Show available targets
	@echo "DocuFlow AI developer targets"
	@echo ""
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  %-16s %s\n", $$1, $$2}'

install: ## Install locked backend and frontend dependencies
	npm ci
	cd $(API_DIR) && uv sync --frozen

check-compose-env: ## Verify .env.compose exists before running Compose
	@test -f $(COMPOSE_ENV_FILE) || \
		(echo "Missing $(COMPOSE_ENV_FILE). Copy .env.compose.example and fill in local values." && exit 1)

compose-config: check-compose-env ## Validate and print the resolved Compose configuration
	$(COMPOSE_CMD) config

dev: check-compose-env ## Start PostgreSQL, API, worker and web with Docker Compose
	$(COMPOSE_CMD) up --build

down: check-compose-env ## Stop and remove the Compose containers (keeps volumes)
	$(COMPOSE_CMD) down

logs: check-compose-env ## Follow Compose logs
	$(COMPOSE_CMD) logs -f --tail=100

migrate-docker: check-compose-env ## Apply migrations inside the API container
	$(COMPOSE_CMD) run --rm api alembic upgrade head

dev-api: ## Run the API with autoreload (native)
	cd $(API_DIR) && uv run uvicorn app.main:app --reload --port 8000 --no-access-log

dev-web: ## Run the web app (native)
	cd $(WEB_DIR) && npm run dev

dev-worker: ## Run the background worker (native)
	cd $(API_DIR) && uv run python -m app.workers.runner

migrate: ## Apply all Alembic migrations (native)
	cd $(API_DIR) && uv run alembic upgrade head

migration: ## Create a migration: make migration m="add table"
	@test -n "$(m)" || (echo 'Usage: make migration m="description"' && exit 1)
	cd $(API_DIR) && uv run alembic revision --autogenerate -m "$(m)"

openapi: ## Export the OpenAPI schema and regenerate the typed client
	cd $(API_DIR) && uv run python -m scripts.export_openapi
	npm run generate:api
	npm run typecheck --workspace @docuflow/api-client

eval: ## Run the deterministic mock extraction evaluation
	cd $(API_DIR) && uv run python -m evaluation.run --provider mock

e2e: ## Run the Playwright E2E suite
	npx playwright test

e2e-install: ## Install the Chromium browser used by Playwright
	npx playwright install chromium

audit: ## Run dependency and secret scans
	cd $(API_DIR) && uv run pip-audit
	npm audit --audit-level=high
	cd $(API_DIR) && uv run python -m scripts.secret_scan

test: test-api test-web ## Run backend and frontend tests

test-api: ## Run backend tests against docuflow_test
	cd $(API_DIR) && uv run pytest

test-web: ## Run frontend unit/component tests
	cd $(WEB_DIR) && npm run test

lint: ## Lint backend and frontend
	cd $(API_DIR) && uv run ruff check .
	cd $(WEB_DIR) && npm run lint

format: ## Format backend and frontend
	cd $(API_DIR) && uv run ruff format .
	cd $(WEB_DIR) && npm run format

typecheck: ## Type-check backend and frontend
	cd $(API_DIR) && uv run mypy app evaluation
	cd $(WEB_DIR) && npm run typecheck

db-up: check-compose-env ## Start only the Compose database
	$(COMPOSE_CMD) up -d db

db-down: check-compose-env ## Stop the Compose database
	$(COMPOSE_CMD) stop db

clean: ## Remove local caches and build output (does not touch the database)
	rm -rf $(WEB_DIR)/.next $(WEB_DIR)/coverage
	rm -rf $(API_DIR)/.pytest_cache $(API_DIR)/.mypy_cache $(API_DIR)/.ruff_cache
