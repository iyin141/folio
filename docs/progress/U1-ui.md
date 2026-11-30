# U1 UI progress

**Phase 1: done** (mock-backed UI). Branch `folio/ui`, only `web/` and this file touched.

## Commits
Scaffold + lockfile; typed client, types, mock API; five pages + theme + orbs; Playwright specs, Dockerfile, README; fixes after the e2e run (see `git log`).

## Files
`web/`: `package.json`, `pnpm-lock.yaml`, `next.config.mjs` (standalone), `lib/{types,api}.ts`, `lib/mock/data.ts`, `app/mock/[[...path]]/route.ts`, `app/{page,books/[id],galaxy,eval,about}`, `components/{AskRun,Orb,EChart,GalaxyView,Nav}.tsx`, `app/globals.css`, `e2e/app.spec.ts`, `playwright.config.ts`, `Dockerfile`, `.dockerignore`, `.env.example`, `README.md`.

## Tests
Playwright, 8 passed / 0 failed (about 50 s): Ask flow end to end (routing cards, 3 chosen, passages with bm25/dense/fused/rerank and up/down deltas, streamed answer, citation click lands on the highlighted passage in the Reader, highlight length = end-start); two-method compare; leaderboard sort (aria-sort asc/desc) and failure filter plus trace; galaxy canvas with 5000 points, search narrows to 3 matches; pan fps probe; mobile static-image fallback; mobile pages without horizontal scroll; About + dark theme; no console errors on the pages checked.
Run with `PW_CHANNEL=chrome pnpm test:e2e` here: Playwright's own Chromium could not be downloaded (cdn.playwright.dev DNS failure), so tests use installed Chrome. `pnpm exec playwright install chromium` works on a normal network and then no channel is needed.
Galaxy fps: the pan probe counts requestAnimationFrame ticks while dragging, about 60 in headless Chrome. It is a rAF rate, not a real GPU frame trace; treat as a rough indication, not the 60 fps trace.

## Screenshots (`web/screenshots/`, gitignored? no: committed as evidence)
ask-1-routing, ask-2-answer, ask-dark, reader, leaderboard, galaxy, galaxy-search, galaxy-mobile, about, mobile-ask, mobile-leaderboard, mobile-about, mobile-reader. Reviewed by eye; fixed: mobile horizontal overflow on /eval (sr-only caption escaping the scroll box, grid min widths), chart legend overlap, mock passages starting mid-sentence, TanStack sorting descending first.

## Mocked
Everything: `/ask` SSE (contract order and field names), `/books`, `/books/{id}`, `/passage`, `/search`, `/galaxy` (5000 synthetic points), `/eval/runs`, `/eval/runs/{id}`, `/eval/leaderboard`. Served by a Next route handler at `/mock/*` when `NEXT_PUBLIC_MOCK=1`. Text is synthetic. Margin note "questions citing this passage" is a stub.

## Astryx outcome
Not used. The npm registry was extremely slow and flaky here (installs of the core deps took tens of minutes), so I did not spend the phase on `@astryxdesign/core`. UI is plain accessible components on CSS variables (light and dark tokens). Can be revisited; components are small and swappable. Also: skills frontend-design/astryx/webapp-testing/theme-factory were not found on this PC, so plan 04's design direction was followed directly.

## Other notes
- Versions: Next 16, React 19, TanStack Table pinned to v8 (v9 is a different API), deck.gl via `@deck.gl/{core,layers,react}`, echarts 6, thinking-orbs 0.3.2, TypeScript 7.
- Not verified: `docker build` (Docker not exercised; Dockerfile follows the standalone pattern, port 80, arm64-capable base). `next start` warns about standalone; tests use it anyway.
- Reader windows long chapters to the 20k-char `/passage` limit.

## Open questions
None blocking.

## Needs from orchestrator
1. `GET /galaxy` shape: UI proposes `{subjects: string[], points: [{id,x,y,s,b,t,a}]}` (s subject index, b benchmark 0/1/2). Tell B3b.
2. `GET /eval/leaderboard?budget=` endpoint (today only the CLI writes this JSON), plus per-row `recall_curve` (k to recall) and `stages` (per-stage latency samples) from B2; the UI charts need them. Types in `web/lib/types.ts`.
3. API CORS or nginx `/api/` for non-compose dev; eval `/runs` has no per-question "cited passages" for the Reader margin note.
4. Archify HTML export for About (placeholder frame at `#archify-diagram`).
5. Compose `web` service should `build: ./web` and drop the nginx placeholder (not edited by me).
