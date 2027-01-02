<!-- BEGIN:nextjs-agent-rules -->

## This is NOT the Next.js you know

This version has breaking changes — APIs, conventions, and file structure may all differ from your training data. Read the relevant guide in `node_modules/next/dist/docs/` (resolved from this file's directory; in monorepos the `next` package may not be visible from the repo root) before writing any code. Heed deprecation notices.

This block is written and re-added by `next dev` — verify at `node_modules/next/dist/server/lib/generate-agent-files.js`. Removing it from a diff only re-creates the uncommitted change; committing it with your work keeps the tree clean.

<!-- END:nextjs-agent-rules -->

## Frontend conventions

- Read the relevant Next.js guide under `node_modules/next/dist/docs/` before using unfamiliar or version-sensitive Next.js APIs.
- Use `src/app/globals.css` as the source of truth for theme colors, typography, section widths, and spacing. Prefer its tokens and Tailwind utilities; do not introduce one-off hard-coded design values.
- Before adding a UI component, check whether shadcn/ui provides an appropriate component and use its supported install flow. Build focused, reusable components rather than large page components.
- Put shared layout primitives (including section width and vertical rhythm) in `src/components/base` and compose pages from them.
- For GSAP in React, use `useGSAP()` from `@gsap/react` so animation contexts are cleaned up correctly; do not substitute a raw effect hook for GSAP lifecycle management.
- Use pnpm for frontend dependency and script workflows. Ask for approval before adding any package.

<!-- BEGIN:nextjs-agent-upgrade -->

## Next.js upgrade reminders

Upgrade reminders emitted by this project's installed Next.js CLI during `next dev` or `next build` are part of the `experimental.agentUpgrade` workflow. Follow these reminders' instructions while respecting user instructions declining upgrades.

<!-- END:nextjs-agent-upgrade -->
