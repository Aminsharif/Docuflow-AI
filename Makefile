# DocuFlow AI — developer commands
#
# GNU Make is optional on Windows. These targets reference the Phase 1+ layout and
# become active as the corresponding tasks land. See docs/IMPLEMENTATION_PLAN.md.
#
# Usage: make help

SHELL := /bin/sh

COMPOSE ?= docker compose
API_DIR := apps/api
WEB_DIR := apps/web
COMPOSE_FILE := docker-compose.yml

.PHONY: help install dev dev-api dev-web dev-worker migrate migration \
        test test-api test-web lint format typecheck db-up db-down clean

help: ## Show available targets
	@echo "DocuFlow AI developer targets"
	@echo ""
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  %-16s %s\n", $$1, $$2}'

install: ## Install locked backend and frontend dependencies
	npm install
	cd $(API_DIR) && uv sync

dev: ## Start the local stack with Docker Compose
	$(COMPOSE) -f $(COMPOSE_FILE) up --build

dev-api: ## Run the API with autoreload (native)
	cd $(API_DIR) && uv run uvicorn app.main:app --reload --port 8000 --no-access-log

dev-web: ## Run the web app (native)
	cd $(WEB_DIR) && npm run dev

dev-worker: ## Run the background worker (native)
	cd $(API_DIR) && uv run python -m app.workers.runner

migrate: ## Apply all Alembic migrations
	cd $(API_DIR) && uv run alembic upgrade head

migration: ## Create a migration: make migration m="add table"
	@test -n "$(m)" || (echo 'Usage: make migration m="description"' && exit 1)
	cd $(API_DIR) && uv run alembic revision --autogenerate -m "$(m)"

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
	cd $(API_DIR) && uv run mypy app
	cd $(WEB_DIR) && npm run typecheck

db-up: ## Start the optional Compose database
	$(COMPOSE) -f $(COMPOSE_FILE) up -d db

db-down: ## Stop the optional Compose database
	$(COMPOSE) -f $(COMPOSE_FILE) stop db

clean: ## Remove local caches and build output (does not touch the database)
	rm -rf $(WEB_DIR)/.next $(WEB_DIR)/coverage
	rm -rf $(API_DIR)/.pytest_cache $(API_DIR)/.mypy_cache $(API_DIR)/.ruff_cache
