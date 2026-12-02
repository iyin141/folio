# VA: wireframe alignment (UI v2)

Branch `folio/ui2-align`. Source of truth: the HTML in `docs/plans/ui-v2/screens/` (the Folio PNGs rendered without CSS). Before and after screenshots (gitignored): `web/screenshots/va/before-*` and `after-*` at 1440 and 390 (ask, reader, galaxy, eval). Control Room tokens, accent only on the primary action and active citations, flat fills, no gradients all kept. No wireframe placeholder text, "NEW" tags, callouts, sample questions or pastel wash shipped.

## Differences: wireframe says / built had / action

### Ask (folio-ask, folio-ask-mobile)
| # | Wireframe | Built had | Action |
|---|---|---|---|
| 1 | Region order Question+scope, Live trace, Passages, Streamed answer; two columns (trace and passages left, answer right) | Stacked: routing, passages, answer, one column | `.ask-grid` (CSS grid areas): two columns from 1000 px, answer sticky on the right. Single column when two methods are compared |
| 2 | Phone: question, collapsible trace, answer, passages strip (swipe), routing cards scroll sideways | Question, trace accordion, passages, answer | Grid areas reorder on phones; passages and routing cards are horizontal scroll strips |
| 3 | Citation click opens the Reader at the passage | Side sheet first, reader one click later | Desktop: click goes straight to `/books/:id?start&end&n&score&from`. Phone: bottom drawer (wireframe: "bottom drawer") with the reader link. Sheet is a bottom drawer under 640 px |
| 4 | Hover on `[1]` highlights Passage #1 | Already existed (active styling) | Kept; added `data-hl` hook and focus handling, tested |
| 5 | Routing card click filters Passages to that book and dims non-matching citations | Cards were links | Card title is a toggle button (aria-pressed); passages list filters ("Retrieved passages (k of n)", "Show all books"); other books' citation chips get `.dim`. Book link moved to a small "Open book" link |
| 6 | Answer actions COPY MD, EXPORT BIB | "Copy answer with citations" (plain text) | "Copy MD" (Markdown with `## Sources`) and "Export BIB" (downloads `folio-sources.bib`, one @book per cited book and chapter from title, author, year, chapter). Client-side only (`lib/cite.ts`) |
| 7 | Question box with char count, "Ask Folio", scope pills, "CMD+K to focus" | Textarea, Ask button in the control row | Char count, "Ask Folio" beside the input (below it on phones), scope pills (scope and book count, retrieval method, budget), Ctrl/Cmd+K focuses the question. All existing controls kept (scope radios, Limit to book, Method, Compare with, Token budget); on phones they form a horizontal scroll strip |
| 8 | Trace header with status and elapsed time, numbered steps | Orb line, "1 / Routing" panel | "Streaming complete (x s)" status; steps "Book router: n books selected", "Retrieve", "Rerank" with measured ms |
| 9 | Passage card: [n] book, chapter, SCORE, BM25 and dense, "Open in Reader" | Card with chips and full text | Header `[n] / book / ch.`, `Score` (hit score), clamped excerpt (4 lines), score chips, "Open in Reader" link on every passage |
| 10 | "1. Query Decomposition, 2 sub-queries" step | n/a | Not built: the backend does no query decomposition. Left out |
| 11 | Structured comparison table inside the answer | n/a | Not built: the answer is plain text with citations |
| 12 | "3 citations verified, follow-up prompt ready" footer | n/a | Not built: nothing is verified or prompted by the backend |
| 13 | Page numbers ("p. 88"), cover images, "MAX ROUTED BOOKS: 4", "INDEX: 1,420 BOOKS" top bar | n/a | Not built: no pages, covers or routed-book cap in the API. Initials tiles stay. Control Room sidebar stays (orchestrator decision 2), so there is no top shell or tab bar |

### Reader (folio-reader)
| # | Wireframe | Built had | Action |
|---|---|---|---|
| 14 | Three columns: Chapter nav, Book page, Citation context | Chapters panel plus text | Three-column layout (stacks under 1100 px) |
| 15 | Book meta card (cover, title, author, year) in the left rail | Page header only | Meta card with initials tile in the rail |
| 16 | Chapter tree marks the chapter with the hit and a link to the cited passage | None | "1 hit" tag and "Cited passage [n]" jump button on the cited chapter |
| 17 | Header: prev, "page x / y", next | Prev/next buttons above and below | Prev, "Chapter x / y", next in the panel header (no pages in the API), buttons repeated below |
| 18 | "Cited passage [1], score" and "matched query" caption | Plain margin note | Caption from `n`, `score`, `from` params: "Cited passage [1] · score 5.880 · characters a-b", "Matched query" |
| 19 | Right rail: "Jumped from Ask query" with "Back to Ask answer" | None | Shown when opened from Ask; the link restores the shareable Ask URL (re-runs the question) |
| 20 | "Ask this chapter" scoped follow-up | "Ask about this book" link | "Ask this book" field and "Ask this book →". Scoped to the book, not the chapter: the ask API has no chapter scope |
| 21 | Selecting text shows [Cite] [Ask about selection] [Copy] | None | Floating toolbar: Cite (copies quote with title, author, chapter), Ask about selection (opens Ask on this book with the text), Copy |
| 22 | Phone: chapter nav is a sticky dropdown "Ch. 4 · p. 88" | Chapter list below text | Sticky chapter select on phones; rail hidden there |
| 23 | Wireframe filler paragraph, SCORE as 0.942 | n/a | Not copied. Score shown is the API's raw hit score (the mock rerank scores are not 0 to 1) |

### Galaxy (folio-library-galaxy)
| # | Wireframe | Built had | Action |
|---|---|---|---|
| 24 | Search and filter bar on top, then canvas (9) with Inspector (3) | Full-bleed canvas with floating cards | Bar, canvas and inspector as in the wireframe; stacks under 1000 px |
| 25 | "N matches highlighted" | "N match" | Reworded |
| 26 | Canvas header "N nodes · drag to orbit · scroll to zoom" | None | Added (text follows 2D or 3D) |
| 27 | Zoom +, zoom -, reset camera | None | Buttons wired to the deck.gl view (`CamCmd`) |
| 28 | Click locks the Inspector and draws three nearest-neighbour lines | Click opened the book | Click selects: inspector shows title, author, subject, indexed chunks (from the book detail), nearest on the map, "Ask this book →", "Open in Reader"; three lines to the nearest points in the layout. "Nearest" is map distance, not a similarity score (API has positions only) |
| 29 | Cluster labels with counts | Legend without counts | Legend chips with counts, isolate on click |
| 30 | 3D ORBIT / 2D UMAP / CLUSTER: TOPIC toggles | 2D / 3D switch | Kept "2D"/"3D" (tests, 2D default for software GL); cluster isolate is the legend. Not a separate toggle |
| 31 | Matching hits turn burnt orange | White outline on matches | Kept: accent only for the primary action and active citations (decision 3) |
| 32 | Phone: 2D pan/pinch scatter, Inspector as bottom sheet | Flat picture plus a searchable list that links to the reader | Kept (V2 decision: phones draw a static picture). Not built: pinch map and tap-inspector on phones |
| 33 | Semantic concept search | Title and author search | Not built: no semantic search endpoint |

### Leaderboard (folio-leaderboard)
| # | Wireframe | Built had | Action |
|---|---|---|---|
| 34 | Cards: Top system, Citation precision, Median latency, Evaluated queries | Routing, F1, Oracle gap, Cost | Top system (F1, method, gap to oracle), Book routing @5 (the API has no citation precision), Median latency (p50), Evaluated queries (n of the top system). Cost per 1k stays in the table |
| 35 | Table: Rank, Method, Routing, F1, Recall, Latency; Rank and Method sticky | Method and metric columns | Rank column added (by NarrativeQA F1); Rank and Method stay in view when scrolling sideways. All metric columns kept |
| 36 | Click a row highlights its point in Chart B | None | Row click or Enter highlights that method in the chart (accent) |
| 37 | Chart B: latency (x) vs accuracy (y) | Cost against F1 | Now p50 latency against F1 (cost is in the table) |
| 38 | Chart A: F1 by hop count | n/a | Not built: no hop-count data |
| 39 | Phone: headline cards 2 x 2; table scrolls horizontally with sticky columns | 1 column; table becomes cards under 640 px | Headline 2 x 2. Tables stay stacked cards on phones (V2 choice; sorted by the select) |
| 40 | Top bar "FILTER: ALL ARCHITECTURES" | Budget select | Kept budget select; no architecture filter |

## Tests
Existing e2e kept; updated only where the UI changed: submit button name "Ask Folio", direct reader jump on desktop (the sheet is covered at 390 px in a new test), "## Sources" in Copy MD, `textContent` for the highlight length. New: wireframe region order and Ctrl+K and char count, routing filter and dimming and hover highlight, Copy MD, Export BIB (download), citation to reader with way back to Ask, reader selection toolbar and Ask this book, phone drawer, galaxy zoom and inspector, leaderboard rank and row highlight. axe scans unchanged and clean.

## Needs / notes
- Real page numbers, cover images, a chapter-scoped ask, query decomposition and hop-count metrics would need backend support.
