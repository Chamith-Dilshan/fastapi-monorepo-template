.DEFAULT_GOAL := help
.PHONY: help install up down logs migrate migration format lint test build hooks clean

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
	  'lint       Run backend and frontend lint checks' \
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
	$(COMPOSE) run --rm backend ruff check --fix app tests
	$(COMPOSE) run --rm backend ruff format app tests

lint:
	$(COMPOSE) run --rm backend ruff check app tests
	$(COMPOSE) run --rm backend ruff format --check app tests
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
