# Control Room UI: the shared design system (from F1 Control Room v2)

Source of truth: `C:/Users/iyino/Videos/F1-project/wt/ui` (read it). This file is the summary
both Folio and Paperlens follow. Where the two differ, the F1 code wins.

Key source files:
- tokens: `app/globals.css` (legacy HSL tokens, `.label-mono`, `.skeleton`, `.page-shell`,
  route fade, nav progress), `styles/theme/f1Theme.ts` (v2 palette), `styles/v2-tokens.css`
  (v2 component classes: `.f1-num`, `.f1-chip`, `.f1-quote`, `.f1-sheet`, `.f1-turn-q`,
  `.f1-table`, `.f1-textarea`, `.f1-select`, layout grids)
- shell: `app/layout.tsx`, `components/Sidebar.tsx`, `components/NavigationProgress.tsx`,
  `components/animations/RouteTransition.tsx`, `components/ThemeToggle.tsx`
- surfaces: `components/Panel.tsx`, `components/EmptyState.tsx`, `components/Skeleton.tsx`,
  `components/ui/GenericTable.tsx`, `components/ui/TableSkeleton.tsx`
- AI flow: `components/v2/OrbStatus.tsx`, `components/v2/Stat.tsx`,
  `features/stewards/Stewards.tsx` + `components/AnswerText.tsx`, `CitationPanel.tsx`, `useAsk.ts`
- fonts: `public/fonts/BarlowCondensed-{500,600,700}.woff2` (vendored, OFL)

## 1. Palette (v2, light and dark)

| Token | Light | Dark |
|---|---|---|
| body background | `#F3EFE7` | `#15161A` |
| surface / card | `#FBF9F5` | `#1C1D22` |
| popover | `#FFFFFF` | `#25262C` |
| muted fill | `#2A25190D` | `#0C0D0F80` |
| text primary | `#1A1A1C` | `#ECE6DA` |
| text secondary | `#5A554B` | `#B3ACA0` |
| text disabled | `#A39C8F` | `#6C685F` |
| border | `#2A251926` | `#ECE6DA1F` |
| border emphasized | `#CFC7B8` | `#43454D` |
| accent | project accent (see below) | project accent |
| accent muted | accent at 15-20% alpha | accent at 20% alpha |

Charcoal and warm sand neutrals. **Dark is the default theme** (next-themes style class
switch on `<html>`, `defaultTheme="dark"`, toggle in the sidebar foot), light works fully.

**One accent, used only for primary actions and live/active states** (F1's rule: "red appears
only through the accent"). Focus rings, links, selection and accent text stay neutral (text
primary). Each project keeps its own accent instead of F1 red, so the three products read as
one family but stay distinct:
- Folio: burnt orange, light `#C2410C`, dark `#EA580C`
- Paperlens: electric blue, light `#1D4ED8`, dark `#3B82F6`

Semantic signals (sparingly, charts/status only): green `#22c55e`, amber `#eab308`, purple
`#a855f7`, gridline opacity 0.08.

## 2. Typography

- **Display** (h1, h2, `.display`, every number that must line up): Barlow Condensed 500/600/700,
  vendored in `public/fonts` and loaded with `next/font/local` (never Google Fonts at build).
  Numbers use tabular lining figures (`font-variant-numeric: tabular-nums lining-nums`).
- **Body**: Inter (next/font/google is fine if it builds offline in CI; otherwise system-ui stack).
- **Mono labels**: DM Mono. `.label-mono` = 10px, uppercase, letter-spacing 0.08em, muted colour.
  Used for panel headers, nav group titles, metadata, small numeric UI.
- Reading text (book passages, paper paragraphs) may keep a serif for long-form reading inside
  passage/quote blocks only; all chrome follows the F1 type system.

## 3. Shell and navigation

- Fixed left **sidebar** on desktop (F1 uses 15% width; use `clamp(200px, 15%, 260px)`):
  logo/wordmark block at top with a one-line mono caption, nav groups with `.label-mono`
  group titles, links in DM Mono uppercase tracking-wider with a 14px lucide-style icon,
  active link = elevated background + 2px accent left border, inactive = text-secondary with
  hover elevation. A foot area with the theme toggle and a "mock data" badge when relevant.
- **Phones**: sidebar hidden; a sticky top bar with horizontally scrollable mono uppercase links.
- Content column offset by the sidebar width, `.page-shell` gutters
  (`padding-inline/block: clamp(1rem, 3vw, 2rem)`), no horizontal page scroll at 375px.
- Thin **navigation progress bar** at the top on route change (accent colour), CSS **route fade**
  (no framer-motion needed), both off under `prefers-reduced-motion`.

## 4. Surfaces and components

- **Panel**: square-ish (radius 4px), 1px subtle border, surface background; optional 40px
  header bar with a `.label-mono` label left and an action slot right, bottom border; body
  padding 16px (20px from sm). Panels are the default container for every section.
- **Page header**: display-font h1, one-line secondary description, optional stat row.
- **Stat**: big display-font tabular number, small unit, secondary caption below (F1 `Stat`).
- **Tables**: `.f1-table` style: collapsed borders, 6px 10px cells, bottom borders only,
  secondary-colour bold headers, tabular numbers, nowrap; horizontal scroll inside the panel
  with a sticky first column where wide.
- **Chips** (citation markers, small counters): pill, 22px tall, emphasized border, muted fill,
  600 weight, hover overlay; the active/cited one uses the accent.
- **Question bubble** (`.f1-turn-q`): right-aligned, max 85%, 14px radius, muted fill.
- **Quote / passage** (`.f1-quote`): 3px left border in text primary, muted fill, 4px radius,
  1.55 line height; `mark` highlights at 22% text-primary mix (accent for the cited span).
- **Side sheet** (`.f1-sheet`): right drawer `min(440px, 100vw)`, popover background, overlay,
  used for citation details / source preview.
- **Inputs**: `.f1-textarea` / `.f1-select`: emphasized border, surface fill, radius ~6px,
  2px text-primary focus outline with 2px offset.
- **Buttons**: primary = accent fill + white text; secondary/ghost = transparent with
  emphasized border, text primary. Only one primary button per view.
- **Skeletons**: shimmer `.skeleton` blocks while loading; **EmptyState** panel with a mono
  label, one sentence, and a next action, for empty corpora (expected on a fresh deploy).
- **AI states**: thinking-orbs via an `OrbStatus` component (searching -> solving ->
  composing -> breathing), size 20, paused for reduced motion, with a one-line status message.
- **Errors**: plain sentence per error code saying what happened and whether retrying helps
  (F1 `ERROR_HELP` pattern).
- **Charts**: ECharts themed from the tokens (text secondary axes, gridlines at 0.08 opacity,
  accent for the highlighted series, neutrals for the rest), legible in both themes.

## 5. Rules

- Accent only on primary actions and live/active states. Never on links, focus or body text.
- Neutral surfaces carry the hierarchy; borders are 1px and subtle; no drop shadows on panels.
- Numbers in display font with tabular figures; labels in DM Mono caps.
- Dark default, light complete; AA contrast in both; visible focus everywhere; reduced motion
  respected.
- No new heavy dependencies to get the look: CSS variables + the existing stack. Astryx is
  optional (it did not install reliably here); copy the look, not the package.
