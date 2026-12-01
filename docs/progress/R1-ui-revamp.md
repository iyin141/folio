# R1: UI revamp to Control Room v2 (Phase 1)

Branch `folio/ui-revamp`. Only `web/` and this file changed. Spec: `docs/CONTROL_ROOM_UI.md`.

## What changed
- `web/app/globals.css`: v2 tokens (charcoal + warm sand, burnt-orange accent `#EA580C` dark / `#C2410C` light), dark default, theme = class `dark|light` on `<html>` (localStorage key `folio-theme` kept, pre-paint script only switches to light). Ported utilities: `.label-mono`, `.num`, `.skeleton`, `.page-shell`, route fade, `#nav-progress`, chip, quote, sheet, textarea/select/input, table, turn bubble.
- Shell: `components/Sidebar.tsx` (desktop fixed `clamp(200px,15vw,260px)`; groups Library [Ask, Galaxy, Books], Benchmark [Leaderboard], About; foot = theme toggle + "mock data" badge; phones get a sticky scrollable top bar with the toggle), `NavigationProgress.tsx`, `RouteFade.tsx`, `ThemeToggle.tsx`, `lib/theme.ts`. `Nav.tsx` and `Orb.tsx` removed. Barlow Condensed via `next/font/local` (`--font-display`).
- `components/ui/`: Panel, PageHeader, Stat, Chip, Quote, Sheet, EmptyState, Skeleton, DataTable (frame; the TanStack table stays on the leaderboard), OrbStatus (wraps thinking-orbs: searching, connecting, solving, composing), ErrorNote (plain sentence per HTTP code, retry advice).
- Pages: Ask (question bubble, orb status, routing cards with neutral score bars and accent for chosen, passages as quotes with mono score chips, citation chips open a side Sheet with the passage and "Open in the reader"), Reader, Galaxy, Leaderboard (stat row, sticky-first-column table, charts), About (OFL credit line for Barlow Condensed). New `/books` list page (the nav needed a Books entry).
- Empty corpus: Ask (button disabled + EmptyState), Books, Galaxy, Leaderboard (and empty failure/timing panels), Reader (no chapters), "no books matched" in routing. The mock serves an empty corpus when cookie `mock-empty=1` is set.
- ECharts themed from CSS variables: text secondary axes, gridlines `--grid` (0.08 alpha), neutral ramp for series, accent only for the best non-oracle method; legible in both themes.
- Screenshots dir is now gitignored (was tracked); `e2e/screens.spec.ts` (run with `SHOTS=1`) writes dark/light at 1280 and 375.

## Deviations
- Dark-theme primary button text is `#15161A`, not white: white on `#EA580C` is 3.6:1 (fails AA), dark ink is 5.1:1.
- Inter and DM Mono are not vendored (next/font/google needs network); stacks name them first and fall back to system-ui / ui-monospace. The Barlow display font is the only loaded face.
- No lucide-react (not installed); the few icons are inline SVG.
- Galaxy subject colours are a categorical palette that avoids the accent.
- Leaderboard series are neutrals only, so 8 methods are close in tone; the highlighted method and tooltips carry the identity.

## Tests
- `PW_CHANNEL=chrome pnpm test:e2e`: 9 passed, 4 skipped (the SHOTS-only screenshot specs; they also passed when run with `SHOTS=1`). Specs updated: citation now opens the sheet (Esc closes, link goes to the reader), theme test uses the class and persistence, mobile test adds /books and /galaxy, new empty-corpus test.
- `pnpm typecheck` and `pnpm build` clean. `.next/standalone/server.js` starts and serves pages; the Barlow files are emitted into `.next/static/media`. Dockerfile.prebuilt untouched.
- Found and fixed: `.sr-only` spans inside `overflow:hidden` panels leaked 165px of horizontal scroll at 375 (panels/scroll boxes now `position: relative`).

## Screenshots reviewed (Read, dark and light, 1280 and 375)
Ask (idle, running, done, sheet), Books, Reader (highlight), Galaxy, Leaderboard, About, empty Ask. Looked right against the F1 look: flat bordered panels, mono caps labels, condensed display headings, accent only on Ask button, chosen routing bars, active nav edge, cited chip. Sidebar group spacing was fixed after the first review pass (selector bug) and not re-screenshotted.

## Open questions
- Should the Books page paginate beyond 200 books? It fetches the first 200 only.
- Vendor Inter and DM Mono woff2 for pixel parity with F1?
- Leaderboard neutral series: add direct end labels or markers if 8 near-grey lines read poorly with real data.
