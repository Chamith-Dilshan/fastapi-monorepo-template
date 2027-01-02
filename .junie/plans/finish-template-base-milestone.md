---
sessionId: session-261230-051247-158y
---

# Status Report

### How to read this
This is the initial repository audit, captured before implementation began. Delivery-step headers below track work completed since then.

### Already in place (outside the spec's task list)
Async FastAPI with routes → services → repositories layering; JWT access tokens and rotating refresh tokens (`family_id`, reuse detection); email OTP verification, password reset and 2FA; Google OAuth; RBAC (`AdminUser`, `StaffUser`); `record_audit_event` plus the `audit_logs` table; structlog, Sentry, OTel and `/metrics`; `/health` and `/health/ready`; Alembic plus `prestart.sh`; first-admin bootstrap; `python -m app.cleanup`; multi-stage non-root backend `Dockerfile`; Traefik overlay that routes only `/api`; a pytest suite with a 90% coverage gate.

### Epic 0 – Repo hygiene
| Task | Status | Evidence / gap |
|---|---|---|
| T0.1 Dev compose file | **Partly done** | `docker-compose.override.yml` exists (Mailpit, ports 5432/8000, test-DB init, hot reload) but `.gitignore` excludes it. It runs `uvicorn --reload`, not `fastapi dev`. |
| T0.2 Root Makefile | **Partly done** | Only `scripts/makefile` exists: it calls `mypy` and `npm run test`, mixes npm and pnpm, and lacks most required targets. |
| T0.3 Rename `dependancies` | **Not started** | 6 imports still use `app.dependancies`. |
| T0.4 CI | **Not started** | No `.github/` folder. |
| T0.5 Pre-commit | **Not started** | No `.pre-commit-config.yaml`. |

### Epic 1 – Backend platform
| Task | Status | Evidence / gap |
|---|---|---|
| T1.1 Encryption helper | Not started | No `core/encryption.py`. `cryptography` is only a transitive dependency. |
| T1.2 Storage | Not started | No `core/storage/`, no `boto3`, no RustFS integration service. |
| T1.3 Background jobs | Not started | No `jobs` table, registry or worker service. |
| T1.4 Scheduler | Not started | The `app.cleanup` command exists, but it runs only from cron. |
| T1.5 Rate limiting | Not started | — |
| T1.6 Security hardening | Not started | CORS allows `*` methods and headers; docs always on; no security headers, TrustedHost or body limit. |
| T1.7 Events and notifications | Not started | — |
| T1.8 Backups | Not started | — |

### Epic 2 – Admin backend
| Task | Status | Evidence / gap |
|---|---|---|
| T2.1 System overview | Not started | Only `/health/ready`. |
| T2.2 Jobs, schedules and backups API | Not started | — |
| T2.3 Audit coverage, filters and export | **Partly done** | Model, writer and `GET /admin/audit-logs` (action/actor/resource filters) exist. Missing: all `auth.*` events, `user.status_changed` naming (currently `user.activated`/`user.deactivated`), `from`/`to`/`actor_email` filters, actor details, CSV export, secret-scan test. |
| T2.4 User administration | **Partly done** | List, role, status and delete exist, with a self-delete guard and audit. Missing: `q`/filters/sort, invite, force sign-out, resend verification, last-admin rule. |
| T2.5 Active sessions | Not started | The family-based refresh tokens it builds on already exist. |

### Epic 3 – Observability
| Task | Status | Evidence / gap |
|---|---|---|
| T3.1 Prometheus and Grafana | Not started | `/metrics` exists and is not public through Traefik (good). |
| T3.2 Dashboards | Not started | — |
| T3.3 App metrics | Not started | HTTP instrumentator only; no multi-process mode. |
| T3.4 Alerts | Not started | — |

### Epic 4 – Frontend
| Task | Status | Evidence / gap |
|---|---|---|
| T4.1 Foundation | Not started | Untouched create-next-app starter (`page.tsx` plus starter SVGs). |
| T4.2 Generated client | Not started | The backend side is ready: `custom_generate_unique_id` exists. |
| T4.3–T4.10 | Not started | — |

### Epic 5 – Testing and deployment
| Task | Status | Evidence / gap |
|---|---|---|
| T5.1 Migration tests | Not started | One initial migration; no upgrade/downgrade/check run. |
| T5.2 E2E | Not started | — |
| T5.3 Frontend image and routing | Not started | Only a placeholder comment in `docker-compose.traefik.yml`. |
| T5.4 Release automation | Not started | — |

### Epic 6 – Documentation
| Task | Status | Evidence / gap |
|---|---|---|
| T6.1 README | Not started | Wrong folders, Python 3.9, PG18 badge, `docker-compose.prod.yml`, broken markdown. |
| T6.2 AGENTS.md | Not started | Only `frontend/AGENTS.md`. |
| T6.3 docs/ | Not started | — |
| T6.4 Housekeeping and release | Not started | `CONTRIBUTING.md` still points to upstream. |

### Bugs and drift found during the check
- **Production image can't start:** the `Dockerfile` CMD uses `uvicorn_worker.UvicornWorker`, but `uvicorn-worker` isn't a dependency.
- **Postgres version change:** the initial plan targeted pg17; the requested runtime is now `pgvector/pgvector:pg19` in Compose and CI. Existing pg17 data volumes are not compatible with pg19.
- **Dead code and leftover files:** `backend/app/emails/email-templates/*` (unused; `renderer.py` uses `templates/`), `backend/app/core/db_init.py` (never imported), `backend/test_main.http`, `FRONTEND_DIR` in `main.py` plus `backend/app/frontend/` in `.gitignore`, `LANGFUSE_*` settings (the spec excludes Langfuse), `scripts/makefile`, the starter SVGs in `frontend/public/`.

### Summary
Done 0, Partly done 4 (T0.1, T0.2, T2.3, T2.4), Not started 36.

# Requirements

### Overview & Goals
Finish the template in two phases. Run everything through Docker (Docker Desktop is already running) and remove dead files and code along the way.
- **Phase 1 – Base milestone (this plan, ends at tag `v0.1.0`):** repo fixes and CI, secrets, storage, jobs, scheduler, rate limits, security, sign-in and app shell, migration tests, frontend deploy. This is the build plan's "Step 1 Base".
- **Phase 2 – Rest of the template spec:** planned as a follow-up once v0.1.0 is tagged (see the Phase 2 Roadmap tab).

### Scope
**In scope (Phase 1):** T6.2, T0.1–T0.5, T1.1–T1.6, T4.1–T4.5, T5.1, T5.3, T5.4, a v0.1.0 README (T6.1 for what exists), T6.4 housekeeping, the `uvicorn-worker` fix, Postgres pinned to pg19, frontend versions from `frontend/package.json`, Node `26.15.1` in CI and `node:26.15.1-trixie` for the frontend image, and removal of the dead files listed in the Status Report.

**Out of scope (deferred to Phase 2):** T1.7, T1.8, T2.1–T2.5, T3.1–T3.4, T4.6–T4.10, T5.2, the full T6.3 docs set.

**Phase boundary:** Step 5 uses private Redis infrastructure for distributed rate limits and a cache abstraction. Cache the current-user lookup for 60 seconds without the password hash; invalidate it only after the user transaction commits. Write requests load the user from PostgreSQL, and rate limits run before database access. Rate limits fall back to in-memory counters if Redis is unavailable; cache misses/errors fall back to PostgreSQL. Jobs and schedules remain PostgreSQL-backed. Never cache tokens, OTPs, or other codes.

### Functional Requirements
- `cp .env.example .env && docker compose up --build` starts **db, redis, prestart, backend, worker, mailpit and frontend**, and all report healthy.
  - Backend at `localhost:8000/health/ready`.
  - Frontend at `localhost:3000`.
  - Mailpit at `localhost:8025`.
- Backend tests run inside Docker against the `app_test` database through a Make target, keeping coverage at 90% or above.
- Each task meets the acceptance criteria in the spec.
- A user can register, verify, sign in (with 2FA), see the role-aware app shell and sign out. Tokens live only in httpOnly cookies.
- `docker compose -f docker-compose.yml -f docker-compose.traefik.yml up` serves the site and `/api` from one domain; `/metrics` stays private.
- CI is green, and tagging `v0.1.0` publishes the backend and frontend images.

### Non-Functional Requirements
- Follow the repo conventions in the spec: layering, commits only in `get_db`, one Alembic migration per schema change, VARCHAR enums, no secrets in logs.
- Keep API names and operation ids stable.
- Every new package is pinned with `uv add` or `pnpm add`. Any Python 3.14 install failure (`croniter`, `boto3`) is reported, never worked around silently.

# Technical Design

### Key Decisions
- **Docker-first dev loop.** Add a `dev` target to `backend/Dockerfile` (dev dependency group plus `tests/`). `docker-compose.override.yml` builds that target and bind-mounts `./backend/app` and `./backend/tests`. `make test` runs `docker compose run --rm backend pytest --cov` against `app_test`. The production stage stays lean.
- **Postgres pg19** everywhere (compose, CI service, and future `pg_dump`). The existing pg17 `db-data` volume cannot be opened by pg19. The user confirmed there is no production data and approved replacing development data; do not remove volumes automatically—the user will run the reset commands manually after reviewing the changes.
- **Traefik** uses the requested pinned image `traefik:v3.8.3`.
- **Remove the Langfuse settings** (the spec excludes them; the agent repo re-adds them).
- **Redis in Step 5:** use the `limits` async API with `redis-py` Redis storage for distributed rate limiting; do not use SlowAPI. Prefix limiter keys with `rl:` and cache keys with `cache:`. Redis is private in Compose and CI.
- **Failure behavior and data boundaries:** rate limiting falls back to in-memory counters if Redis fails. Cache current-user lookup data for 60 seconds without the password hash; write requests always load the user from PostgreSQL. Invalidate changed users only after their transaction commits. Cache misses/errors fall back to PostgreSQL. Never cache tokens, OTPs, or other codes. Jobs and schedules continue to use PostgreSQL.
- **Rate-limit transaction behavior:** remove the planned PostgreSQL `rate_limit_counters` table and its cleanup job. Persist failed OTP attempt counts through an explicit `InvalidOTPException.persist_on_error` policy handled by `get_db`; services and repositories still do not commit. Cover this rollback boundary with a regression test.
- **RustFS** is the pinned, Apache-2.0 local S3-compatible integration target; use dedicated test credentials, not application S3 credentials.
- **Frontend runtime versions:** use the dependency versions and `pnpm@12.31.0` declared in `frontend/package.json`; CI uses Node `26.15.1`, and the frontend image uses `node:26.15.1-trixie`.
- **Frontend runs as a compose service.** In dev it runs `pnpm dev` with a bind mount; in prod it uses the standalone multi-stage image. `API_URL=http://backend:8000` is server-only, so the browser reaches the backend only through the BFF proxy.
- **Worker reuses the backend image** with `command: python -m app.worker`, in both the base compose and dev.

### Proposed Changes
- **Hygiene:**
  - Commit the override file.
  - Move the Makefile to the repo root with `help`, `up`, `down`, `logs`, `migrate`, `migration`, `format`, `lint`, `test`, `client` and `hooks` targets.
  - Rename `dependancies` to `dependencies`.
  - Add `uvicorn-worker`.
  - Delete the dead files from the Status Report.
  - Add the root `AGENTS.md` and `CLAUDE.md`.
- **CI** in `.github/workflows/ci.yml`:
  - `backend` job: ruff check, ruff format `--check`, pyrefly, then alembic `upgrade → downgrade base → upgrade` and `check`, then pytest.
  - `frontend` job.
  - `docker` job.
  - `security` job (from T1.6).
- **Platform modules**, following the existing `core/` patterns:
  - `core/encryption.py` and `core/encrypted_type.py`.
  - `core/storage/{base,local,s3}.py`, plus the `stored_files` model, repository, service and `api/v1/files.py`.
  - `app/jobs/{registry,schedules}.py` and `app/worker.py`, plus the `jobs` model and migration. `app.cleanup` is wrapped as `housekeeping.cleanup`.
  - `core/rate_limit.py` backed by the `limits` async API and Redis, plus a `core/cache.py` abstraction with PostgreSQL loader fallback; cache the current-user lookup for 60 seconds without its password hash, invalidate only after commit, and bypass cache on write requests.
  - Security middleware in `core/middleware.py`, plus new settings in `core/config.py`.
- **Each new setting** is added to both `core/config.py` and `.env.example`.
- **Frontend:**
  - shadcn/Tailwind 4, TanStack Query, RHF + Zod and Vitest.
  - `src/lib/env.ts`.
  - `@hey-api/openapi-ts` generating into `src/client/` from `backend/scripts/export_openapi.py`.
  - BFF route handlers in `src/app/api/auth/*` and `src/app/api/proxy/[...path]`.
  - The request-interception file (name checked against the docs in `node_modules/next/dist/docs/`).
  - `(auth)` pages and the `(app)` shell.
  - `frontend/Dockerfile` (standalone).
  - A Traefik frontend router at lower priority than `/api`.

### Architecture Diagram
```mermaid
graph LR
  Browser --> Frontend
  Frontend -->|BFF proxy| Backend
  Backend --> DB[(Postgres 19)]
  Worker --> DB
  Backend -->|enqueue| DB
  Backend -->|rate limits rl:| Redis[(Private Redis)]
  Backend -.->|cache abstraction cache:| Redis
  Backend --> Storage[Local or S3/R2]
  Backend --> Mailpit
  Traefik --> Frontend
  Traefik -->|/api| Backend
```

### Risks
- The pg17 → pg19 upgrade can't reuse the existing volume. Preserve data first or get explicit approval before creating a fresh dev volume; never run pg19 against the existing pg17 volume.
- `make` on Windows needs Git Bash or WSL. Mitigation: the README also lists the raw `docker compose` commands.
- Next.js 16 names (the interception file, `output: "standalone"`) must be checked against the bundled docs.
- `croniter` or `boto3` may fail on Python 3.14. Fallbacks as defined in the spec: fixed intervals for the scheduler; report anything else.
- Redis may be unavailable. Rate limits then use process-local in-memory counters, which are not shared across instances; current-user cache reads fall back to PostgreSQL.

# Phase 2 Roadmap

After v0.1.0, write a follow-up plan in the spec's build-order waves:

1. **Events and backups:** T1.7 live events and notifications; T1.8 database backups plus `scripts/restore.sh`.
2. **Admin backend:** T2.1 system overview, T2.3 audit completion (auth events, filters, CSV export), T2.4 user admin (invite, last-admin rule, search), T2.5 active sessions, then T2.2 jobs, schedules and backups API.
3. **Admin and account UI:** T4.6 account pages, T4.7 admin users, T4.8 admin audit, T4.9 admin system and jobs, T4.10 live events and notification bell.
4. **Observability:** T3.3 app metrics, then T3.1 Prometheus and Grafana, T3.2 dashboards, T3.4 alert rules.
5. **E2E:** T5.2 Playwright against the full compose stack.
6. **Docs:** T6.3 `docs/` set, final T6.1 README refresh, and a `v0.2.0` changelog entry.

# Testing

### Validation Approach
After every stage, the agent:
- runs `docker compose up --build -d` and checks every service is healthy with `docker compose ps`;
- runs the backend gates in the container: ruff check, ruff format `--check`, pyrefly, and `pytest --cov` at 90% or above;
- runs the frontend gates: `pnpm lint`, `typecheck`, `test` and `build`.

### Key Scenarios
- Fresh `.env` from `.env.example` → `/health/ready` returns 200, and a registration email appears in Mailpit.
- Alembic `upgrade head → downgrade base → upgrade head` and `alembic check` pass.
- Encryption: round trip, key rotation, and tampered tokens rejected.
- Storage: the same tests pass on local disk and on RustFS; invalid keys are rejected.
- Jobs:
  - two workers never claim the same job;
  - retries back off and end `dead`;
  - the reaper recovers a crashed job;
  - `dedupe_key` blocks duplicates;
  - a job enqueued in a rolled-back transaction never exists.
- The scheduler creates one job per slot, even with several workers running.
- Rate limits:
  - the limit trips at the exact count;
  - a 429 carries `Retry-After`;
  - a failed login still counts.
- Redis rate limits and current-user cache (Step 5): verify `rl:`/`cache:` key isolation, distributed limiter behavior, in-memory fallback when Redis is unavailable, PostgreSQL fallback for cache reads, omission of password hashes, post-commit invalidation, write-path PostgreSQL reads, and rate limiting before any database query.
- Security:
  - headers appear on both normal and error responses;
  - a bad `Host` is rejected;
  - an oversized body returns 413;
  - docs are hidden in production.
- Frontend:
  - `/` redirects correctly;
  - BFF refresh and CSRF logic and the `next` validation work;
  - auth-form validation, the 2FA step, resend cooldown and 429 handling work;
  - navigation is role-aware.
- With the Traefik overlay, the site and `/api` are served from one host, and `/metrics` is unreachable.

### Edge Cases
- The suite refuses to run when `TEST_DB` equals `POSTGRES_DB` (existing guard).
- Placeholder secrets fail outside local; CI uses random values.
- Rate limiting is off in tests unless a test turns it on.
- Redis is enabled as private rate-limit/cache infrastructure in Step 5; only current-user lookup data is cached, for 60 seconds, without password hashes.

# Delivery Steps

### ✓ Step 1: Repo hygiene, dead-code cleanup and Docker-first dev stack
A fresh clone runs `docker compose up --build` with a working dev and prod backend image, and tests run in Docker.

- T6.2: add root `AGENTS.md` (conventions, layering, commands, never-do list) and a `CLAUDE.md` that points to it.
- T0.1: remove `docker-compose.override.yml` and `.gitkeep` from `.gitignore` and commit the override. Switch to `fastapi dev --host 0.0.0.0`, mount `backend/tests`, and build the new `dev` Dockerfile target.
- Add `uvicorn-worker` with `uv add` so the production gunicorn CMD starts. Tidy the `ENV` block in `backend/Dockerfile`.
- Pin `pgvector/pgvector:pg19` in `docker-compose.yml` and the CI database service.
- T0.3: rename `app/dependancies` to `app/dependencies` and update all imports.
- Remove dead code:
  - `app/emails/email-templates/`, `app/core/db_init.py`, `backend/test_main.http`;
  - `FRONTEND_DIR` in `main.py` and its `.gitignore` line;
  - the `LANGFUSE_*` settings in `config.py` and `.env.example`;
  - `scripts/makefile`.
- T0.2: root `Makefile` with `help`, `install`, `up`, `down`, `logs`, `migrate`, `migration`, `format`, `lint`, `test` (pytest in the container against `app_test`), `build` and `clean`; pnpm and uv only.
- Verify: the stack is healthy, a registration email reaches Mailpit, and `make test` passes with coverage at 90% or above.

### ✓ Step 2: CI pipeline, pre-commit and migration checks
Every PR runs the same gates a developer runs locally, including migration round-trips.

- T0.5: `.pre-commit-config.yaml` (ruff --fix, ruff format, pyrefly, EOF and whitespace fixers, large-file check, private-key detector), a `make hooks` target, and a note in `CONTRIBUTING.md`. Black is removed (user decision: Ruff is the only formatter).
- T0.4: `.github/workflows/ci.yml`:
  - `backend` job: pg19 service, `setup-uv`, ruff check, ruff format `--check`, pyrefly, pytest, with random secrets;
  - `frontend` job: lint and build for now;
  - `docker` job: build the backend image;
  - uv and pnpm caches, plus concurrency cancel.
- T5.1: a CI step running `alembic upgrade head → downgrade base → upgrade head` and `alembic check`, plus a pytest test asserting every migration has both upgrade and downgrade bodies.
- Verify: `pre-commit run --all-files` passes; the migration round-trip passes locally in Docker.

### ✓ Step 3: Encrypted secrets and storage abstraction
The backend can encrypt values at rest and store files on local disk or S3/R2 behind one interface.

- T1.1: add `cryptography`.
  - `core/encryption.py` (MultiFernet `encrypt`, `decrypt`, `rotate`; `EncryptionNotConfigured` and `DecryptionError`).
  - `core/encrypted_type.py` `EncryptedString`.
  - `ENCRYPTION_KEYS` setting.
- T1.2: add `boto3`.
  - `core/storage/base.py`, `local.py` (HMAC-signed URLs through an app route) and `s3.py` (`asyncio.to_thread`, SigV4).
  - Key validation.
  - `stored_files` model and migration, `FileService` (`MAX_UPLOAD_MB`, allowed content types), and `api/v1/files.py` (upload, signed URL, soft delete).
- Add a pinned RustFS service under the `storage` profile in the override, plus a RustFS integration marker and CI service.
- Document all new settings in `.env.example`, and add tests for every acceptance case.

### ✓ Step 4: Background jobs, worker service and scheduler
A Postgres-backed job queue runs in a `worker` container, with scheduled housekeeping.

- T1.3:
  - `jobs` model and migration (with indexes and a partial unique `dedupe_key`).
  - `app/jobs/registry.py` (`@job` decorator, `enqueue` inside the caller's transaction, `JobContext`, `RetryLater`/`PermanentFailure`).
  - `app/worker.py`: SKIP LOCKED claiming, `WORKER_CONCURRENCY`, `LISTEN jobs_new` plus polling, backoff, reaper, graceful SIGTERM shutdown and structlog state logging.
- Add a `worker` service to `docker-compose.yml` (backend image, `python -m app.worker`, depends on `prestart`), plus a dev override with reload.
- T1.4: add `croniter` (fallback: fixed intervals).
  - `app/jobs/schedules.py`.
  - A scheduler loop guarded by `pg_try_advisory_lock`, with slot `dedupe_key`.
  - `housekeeping.cleanup` at 03:00 UTC (the `python -m app.cleanup` CLI keeps working).
  - Finished-job pruning (`JOB_RETENTION_DAYS`).
- Remove the cron comment from `docker-compose.yml`.
- Add tests for each acceptance case in T1.3 and T1.4.
- Verification: Docker-backed tests pass (232 passed, 1 skipped) with 94.67% coverage; job-specific tests pass (33 passed), Pyrefly and Ruff pass, and the PostgreSQL 17 migration plus dev worker service are healthy.

### ✓ Step 5: Rate limiting and security hardening
Sensitive routes are throttled across workers with Redis, OTP attempts survive request rollback, and responses carry safe defaults. Current-user lookups are cached for 60 seconds without password hashes, with post-commit invalidation and PostgreSQL reads on write requests.

- T1.5:
  - `core/rate_limit.py`: use the `limits` async API with `redis-py` Redis storage and the `rl:` key prefix; use in-memory rate limiting if Redis is unavailable.
  - `rate_limit(...)` dependency, `TooManyRequestsException` (429 with `Retry-After`) and `X-RateLimit-Remaining`.
  - Apply it to login, register, verify request, forgot and reset password, and 2FA verify.
  - Do not add a PostgreSQL rate-limit table, migration, or counter-cleanup job.
  - Persist failed OTP attempt increments through `InvalidOTPException.persist_on_error` and centralized `get_db`; add a rollback regression test and keep service/repository commits out.
- T1.6:
  - Security-headers middleware (HSTS in production only; `no-store` on `/auth`).
  - `TrustedHostMiddleware` with `ALLOWED_HOSTS`.
  - `MAX_REQUEST_BODY_MB` limit.
  - Explicit CORS methods and headers.
  - `ENABLE_DOCS` gating `/docs`, `/redoc` and `/openapi.json`.
- Add a private Redis service with a health check to base Compose and CI; do not publish its port to the host. Keep jobs and schedules in PostgreSQL.
- Add a cache abstraction using the `cache:` key prefix with PostgreSQL fallback on Redis errors. Cache the current-user lookup for 60 seconds and exclude the password hash. Invalidate user entries only after the transaction commits; write requests load the user from PostgreSQL. Never cache tokens, OTPs, or other codes.
- Add a CI `security` job (`pip-audit`, `pnpm audit --prod`; fails on high or critical only).
- Add the new settings to `config.py` and `.env.example`, and set `ALLOWED_HOSTS` in the compose files.
- Add tests proving a repeated current-user request avoids a user query, a deactivated user is refused immediately after committed invalidation, a write request reads PostgreSQL, and a rate-limited request performs no database query; retain tests for each other acceptance case.
- Verification: Docker backend suite: 257 passed, 1 skipped, 93.98% coverage; Ruff lint/format and Pyrefly pass; backend, PostgreSQL, Redis, Mailpit and worker are healthy in Compose.

### ✓ Step 6: Frontend foundation, generated client and frontend container
The Next.js app is a clean, typed foundation running as a compose service, with a generated API client.

- Read `frontend/AGENTS.md` and `node_modules/next/dist/docs/` first.
- T4.1:
  - shadcn/ui, Tailwind 4 tokens, TanStack Query, Zod, lucide, and Vitest with Testing Library. Defer `react-hook-form`, `@hookform/resolvers`, `sonner`, and `date-fns` until needed, per user decision. Defer `next-themes`; use the global CSS/Tailwind theme strategy unless the user later requests a theme provider.
  - `typecheck` and `test` scripts.
  - The folder structure from the spec, and Zod-validated `src/lib/env.ts`.
  - Remove the starter page and the SVGs in `public/`.
  - Keep the working foundation landing page at `/`; defer the auth-aware root redirect until the Step 7 login/dashboard destinations exist. Add `frontend/.env.example` and a README section.
- T4.2: `backend/scripts/export_openapi.py`, `openapi-ts.config.ts` generating `src/client/` (base URL = BFF proxy), `make client`, and a CI diff check.
- T5.3:
  - `output: "standalone"` and a multi-stage non-root `frontend/Dockerfile` with a health check.
  - Use `node:26.15.1-trixie` as the frontend image base; CI uses Node `26.15.1` and pnpm `12.31.0` to match `frontend/package.json`.
  - A `frontend` service in `docker-compose.yml` (`API_URL=http://backend:8000`), plus a dev override running `pnpm dev`.
  - A Traefik router for `Host(${DOMAIN})` at lower priority than `/api`.
  - Add the frontend image build to the CI `docker` job.
- Extend the Makefile and CI frontend job with `typecheck` and `test`. Verify that the full stack is healthy in Docker.

### * Step 7: BFF authentication, auth pages, app shell and v0.1.0 release
Users sign in through httpOnly cookies, use the role-aware shell, and the base milestone is tagged v0.1.0.

- T4.3:
  - `src/app/api/auth/*` handlers (login, register, logout, 2FA verify, Google exchange) that set httpOnly cookies.
  - `src/app/api/proxy/[...path]` with a single-flight refresh and streaming passthrough.
  - Origin/`Sec-Fetch-Site` CSRF check and the `serverFetch` helper.
  - Route protection with validated `next`.
  - `/auth/callback` matching `oauth.py`.
- T4.4: `/login` (with the 2FA step), `/register`, `/verify-email` (cooldown), `/forgot-password` and `/reset-password`. Validation mirrors `backend/app/dtos/`; errors are mapped from `exception_handlers.py`, including 429 `Retry-After`.
- T4.5: `(app)/layout.tsx` with sidebar/drawer, top bar, user menu and theme styling via the global CSS/Tailwind strategy; defer a theme provider or toggle until requested. Include role-based navigation, `useCurrentUser`, an `/admin/*` guard, a `/dashboard` placeholder, the root redirect once auth destinations exist, and not-found, error and loading UI.
- Component and unit tests for each piece.
- Release:
  - T5.4: release workflow pushing images to GHCR on `v*` tags, plus `.github/dependabot.yml`.
  - T6.1: README rewritten to describe only what exists, with Docker-first quick start.
  - T6.4: rewrite `CONTRIBUTING.md`, add `scripts/check_env_example.py` to CI, and add `CHANGELOG.md`.
  - Tag `v0.1.0`.

Phase 2 starts after the `v0.1.0` tag and review.
Review Step 5 before continuing with Step 6.

