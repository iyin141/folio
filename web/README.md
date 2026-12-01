# Folio web

Next.js (App Router, React 19, TypeScript, `output: "standalone"`). Pages: Ask `/`, Books `/books`, Reader `/books/[id]`,
Galaxy `/galaxy`, Leaderboard `/eval`, About `/about`. Owner: U1. Plan: `docs/plans/04_FOLIO_BOOKS_RAG_UI.md`.

Stack: TanStack Query and Table, Apache ECharts, deck.gl, thinking-orbs, plain components on CSS variables
(Control Room v2 design system, spec in `docs/CONTROL_ROOM_UI.md`; dark default, light via a class on `<html>`,
tokens in `app/globals.css`, shared components in `components/ui/`). Fonts: Barlow Condensed is vendored in
`public/fonts` (SIL OFL); Inter and DM Mono are used when installed and fall back to system stacks. Astryx is not used (see `docs/progress/U1-ui.md`).

## Run against the mock (no backend)

```bash
cd web
pnpm install
NEXT_PUBLIC_MOCK=1 pnpm dev          # http://localhost:3010   (PowerShell: $env:NEXT_PUBLIC_MOCK=1; pnpm dev)
```

`NEXT_PUBLIC_MOCK=1` points the client at `/mock/*`, a Next route handler (`app/mock/[[...path]]/route.ts`) that serves
`/ask` (SSE in the contract order: routing, retrieval, rerank, token*, citations), `/books`, `/books/{id}`,
`/books/{id}/passage`, `/search`, `/galaxy` (5,000 synthetic points), `/eval/runs`, `/eval/runs/{id}` and
`/eval/leaderboard`. Data is deterministic and synthetic (`lib/mock/data.ts`). A "mock data" badge shows in the sidebar foot. A cookie `mock-empty=1` makes the mock serve an empty corpus (to see the empty states).

## Run against the real API

```bash
NEXT_PUBLIC_API_URL=http://localhost:8000 pnpm dev      # a local uvicorn; CORS must allow http://localhost:3010
```

Behind the compose nginx the default `NEXT_PUBLIC_API_URL=/api` is right (nginx strips `/api/` and proxies to `api:8000`).
`NEXT_PUBLIC_*` values are inlined at build time, so set them before `pnpm build` / `docker build`.

Endpoints the real backend does not have yet (the UI proposes their shape in `lib/types.ts`): `GET /galaxy`,
`GET /eval/leaderboard?budget=` (today only the CLI writes this JSON), and the per-method `recall_curve` and per-stage
`stages` latency samples on its rows.

## Tests

```bash
pnpm exec playwright install chromium       # once
pnpm test:e2e                                # builds with the mock on, serves on :3010, runs e2e/, writes screenshots/
pnpm typecheck
SHOTS=1 PW_CHANNEL=chrome pnpm test:e2e screens.spec.ts   # review screenshots, dark and light, 1280 and 375
```
`PW_CHANNEL=chrome` uses the installed Chrome when Playwright's own browser download is unreachable.

## Docker

```bash
docker buildx build --platform linux/arm64 -t folio-web ./web      # or plain `docker build`
docker run --rm -p 8080:80 folio-web
```

The image listens on port 80 (what compose's nginx expects at `web:80`) and serves the standalone server.
Build args: `NEXT_PUBLIC_API_URL` (default `/api`), `NEXT_PUBLIC_MOCK` (default `0`).
