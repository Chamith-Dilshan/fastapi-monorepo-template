# Repository guidance

Read this file before changing the project. Frontend changes must also follow
`frontend/AGENTS.md`.

## Architecture and conventions

- Keep backend request handling layered: API routes and DTOs call services;
  services use repositories for persistence. Do not bypass these layers for
  convenience.
- Use the async SQLAlchemy database dependency and keep transaction commit and
  rollback behavior centralized in `get_db`.
- Add one Alembic migration for each schema change. Persist enum values as
  `VARCHAR`, not native PostgreSQL enums.
- Preserve existing API paths and operation IDs unless a requirement explicitly
  calls for a change.
- Never log passwords, tokens, OTPs, API keys, or other secrets. Browser auth
  tokens belong only in `httpOnly` cookies, never browser storage.
- Add or update tests for behavior changes. Keep the configured 90% backend
  coverage threshold; do not weaken or skip tests to make a check pass.

## Development and validation

- The supported full-stack development environment is Docker Compose. Use the
  root Makefile where `make` is installed; on Windows, use Git Bash or WSL, or
  run the equivalent `docker compose` commands directly.
- Backend checks and tests run in the Compose backend container, with tests
  using `app_test`. Do not run destructive tests against the configured app DB.
- Use `uv` for Python dependency management and `pnpm` for frontend dependency
  management. Do not introduce `pip`, `npm`, or `yarn` workflows.
- Verify Compose and migration changes before considering them complete; report
  environmental blockers rather than claiming checks passed.

## Never

- Do not commit generated secrets or copy real credentials into examples,
  tests, logs, or documentation.
- Do not create tables from application startup; schema changes belong in
  Alembic migrations.
- Do not silently change the planned PostgreSQL version or remove user changes
  unrelated to the requested work.
