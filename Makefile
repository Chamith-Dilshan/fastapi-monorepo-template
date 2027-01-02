.DEFAULT_GOAL := help
.PHONY: help install up down logs migrate migration format lint frontend-format-check frontend-typecheck frontend-test frontend-e2e client test build hooks clean

COMPOSE ?= docker compose

help:
	@printf '%s\n' \
	  'install    Install frontend and backend dependencies' \
	  'up         Build and start the development stack' \
	  'down       Stop the stack without deleting database volumes' \
	  'logs       Follow service logs' \
	  'migrate    Apply database migrations' \
	  'migration  Create a migration (set message="...")' \
	  'format     Format backend code' \
	  'frontend-format-check  Check frontend formatting' \
	  'lint       Run backend and frontend lint checks' \
	  'frontend-typecheck     Typecheck frontend' \
	  'frontend-test          Run frontend unit tests' \
	  'frontend-e2e           Run frontend browser tests' \
	  'client     Export OpenAPI and regenerate the frontend client' \
	  'test       Run backend tests with coverage in Docker' \
	  'build      Build Compose images' \
	  'hooks      Install the pre-commit Git hook' \
	  'clean      Stop services and remove orphan containers'

install:
	uv sync --project backend
	cd frontend && pnpm install --frozen-lockfile

up:
	$(COMPOSE) up --build -d

down:
	$(COMPOSE) down --remove-orphans

logs:
	$(COMPOSE) logs --follow --tail=100

migrate:
	$(COMPOSE) exec backend alembic upgrade head

migration:
	$(COMPOSE) run --rm backend alembic revision --autogenerate -m "$(message)"

format:
	$(COMPOSE) run --rm backend ruff check --fix app tests scripts
	$(COMPOSE) run --rm backend ruff format app tests scripts

frontend-format-check:
	cd frontend && pnpm exec prettier --check .

frontend-typecheck:
	cd frontend && pnpm exec tsc --noEmit

frontend-test:
	cd frontend && pnpm exec vitest run

frontend-e2e:
	cd frontend && pnpm exec playwright test

client:
	uv run --project backend python backend/scripts/export_openapi.py
	cd frontend && pnpm exec openapi-ts

lint:
	$(COMPOSE) run --rm backend ruff check app tests scripts
	$(COMPOSE) run --rm backend ruff format --check app tests scripts
	$(COMPOSE) run --rm backend pyrefly check
	cd frontend && pnpm lint

test:
	$(COMPOSE) up -d --wait redis
	$(COMPOSE) run --rm backend pytest --cov=app --cov-report=term-missing

build:
	$(COMPOSE) build

hooks:
	uv run --project backend pre-commit install

clean:
	$(COMPOSE) down --remove-orphans
