## Frontend

The frontend is a Next.js app using Tailwind CSS 4 and the shared design tokens in `src/app/globals.css`. Prefer token-backed Tailwind utilities and the reusable components in `src/components/base` over page-specific spacing or hard-coded colors.

## Docker development

From the repository root, copy `.env.example` to `.env`, then start the full development stack:

```powershell
Copy-Item .env.example .env
docker compose up --build
```

The frontend is available at [http://localhost:3000](http://localhost:3000). The Compose override runs `pnpm dev` with the frontend source mounted into the container.

## Checks

The repository root Makefile exposes frontend checks (requires `make` and `pnpm`):

```text
make frontend-format-check
make frontend-typecheck
make frontend-test
make frontend-e2e
make client
```

CI uses Node `26.15.1` and pnpm `12.31.0`, matching the frontend package configuration. Browser tests start the app and check this frontend locally; they do not depend on an external demo site.
