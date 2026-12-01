# Folio: how to integrate the new UI

Read `../../shared/UI_KITS_PLAYBOOK.md`, `SCREENS.md`, `../04_FOLIO_BOOKS_RAG_UI.md` and `../CONTEXT.md` first. Plan 04 stays the source of truth for stack and pages. Follow `../../HANDOFF.md` for how work is run (one agent per feature, worktrees, phase gates).

## Kit map
| Page | Astryx | React Bits | Watermelon | Coconut | thinking-orbs |
| --- | --- | --- | --- | --- | --- |
| Ask | Question shell | Soft empty-state background | none | Book routing cards, passage cards, citation chips | `searching` (routing), `connecting` (retrieving), `solving` (reranking), `composing` (answer) |
| Reader | Reading layout | none | none | Chapter nav buttons | none |
| Galaxy | Full-bleed canvas page | none | none | Legend and search | none |
| Leaderboard | Dashboard | none | Headline cards layout | Sortable table controls | none |
| About | Article | none | About sections | none | none |

## Interactivity
- Live retrieval trace while the answer streams: routing cards (cover initials, score bar), passages with BM25, dense, fused scores and rerank arrows, then the streamed answer with numbered citations.
- Click a citation: open the Reader at that passage with `?start=&end=` highlight.
- Method switcher: compare two retrieval configs side by side for the same question.
- Galaxy: hover shows title and author; search flies the camera to matches; toggle benchmark books.
- Leaderboard: sortable methods by budgets, failure filter by type, open any trace.

## Responsive
Trace collapses into an accordion above the answer on mobile; galaxy falls back to a static image; tables become cards under 640 px. Orbs respect reduced motion.

## 3D
Optional 3D point-cloud mode for the book galaxy (deck.gl or three.js) with camera fly-to on search; keep the 2D scatter as default and the mobile fallback.

## Usability
Example questions on empty state; persistent "limit to book" picker; copy answer with citations; shareable URL per question; honest "not found in the library" state; show retrieval cost and latency per answer.

## Tests
Plan 04 testing section (known NarrativeQA question: routing cards, passages, streamed answer, citation opens reader; galaxy 60 fps with 5,000 points; leaderboard sort and failure filter). Plain commit messages, no co-author trailer.

## Screenshots and portfolio handoff (do this after the UI is built)
Follow `C:/Users/iyino/Videos/Portfolio/docs/PROJECT_INTAKE_SPEC.md` exactly. In short: find the `fire-crawl` repo and the `camoufox` folder in `C:/Users/iyino/Videos/`, start Firecrawl locally with Camoufox, capture every page in `SCREENS.md` at 1440 px and 390 px, write the case study (`meta.json` + `case-study.md`) from facts in this repo only, then copy the screenshots, the Stitch screens and the case study into the Portfolio repo under `content/projects/<slug>/`, `public/projects/<slug>/` and `design/projects/<slug>/`, and write `docs/progress/intake-<slug>.md` there. Use the slug named in the spec (F1 app `f1-control-room`, F1 docs `f1-docs-site`, Folio `folio`, PaperLens `paperlens`).
