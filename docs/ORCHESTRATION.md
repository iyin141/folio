# Folio orchestration contract (read before any edit)

Several agents build Folio in parallel, one branch each. The orchestrator
reviews every phase and does every merge. This file keeps the branches from
colliding. If a rule here blocks you, stop and report it; do not work around it.

Plans: `docs/plans/03_FOLIO_BOOKS_RAG_BACKEND.md` (backend),
`docs/plans/04_FOLIO_BOOKS_RAG_UI.md` (UI), `docs/plans/00_RESOURCES_AND_SKILLS.md`
(libraries). Where this file and a plan disagree, **this file wins**.

## User decisions that override the plans

- **Reader LLM = Claude headless** (`claude -p` on the logged-in subscription). No
  `ANTHROPIC_API_KEY` anywhere. The Claude API reader and Ollama are optional
  ablations behind the same `Reader` interface; Ollama is a compose profile only.
- **Reader eval cap:** 200 NarrativeQA + 200 QuALITY questions per method, **4k
  budget only**, reader `claude-haiku-5-5`. Retrieval metrics (routing@k, recall
  proxy@k) need no LLM and run on the full sets, all budgets.
- **Book synopses** for routing: a small local model (e.g. Qwen2.5-3B-Instruct)
  on a Kaggle/Colab GPU in the same notebook as the embedding run. Never Claude.
  A no-LLM variant (title + author + subjects + opening text) is an ablation.
- **Tracing = Langfuse v2** (Postgres only; own DB `langfuse` in the compose
  Postgres). Tracing must be optional: no Langfuse env = no-op, tests never need it.
- **Postgres runs in compose** (`pgvector/pgvector:0.8.0-pg17` image is fine, plain
  postgres also fine), with a backup sidecar. Not Neon.
- **Where work runs:** this PC = code + tests + a 20-50 book smoke corpus. The
  Oracle VM (arm64, 4 cores, 24 GB, shared with other apps) = full corpus, dataset
  downloads, real evals. Every image builds for `linux/arm64`.
- The reader package lives at `folio/reader/claude_headless/` (plan says
  `packages/reader/claude_headless/`; same thing, flat layout).
- `$ per 1k questions` = the CLI's `total_cost_usd`, labelled "equivalent cost".

## Branches and worktrees

| Agent | Branch | Worktree | Scope |
|---|---|---|---|
| orchestrator | `folio/integration` | `folio/` (main checkout) | scaffold, shared files, merges |
| B0 infra | `folio/infra` | `folio/wt/infra` | compose, Dockerfiles, DB schema + migrations, Celery app, CI, Makefile, VM runbook |
| B2 eval | `folio/eval` | `folio/wt/eval` | dataset loaders, metrics, bootstrap CIs, eval runner, leaderboard |
| B1 ingest | `folio/ingest` | `folio/wt/ingest` | Gutenberg ingest, chapters, chunking, Qdrant indexes, `/search`, `/books` |
| B3a reader | `folio/reader` | `folio/wt/reader` | Claude headless reader, LangGraph ask graph, `/ask` SSE, MCP server |
| B3b retrieval | `folio/retrieval` | `folio/wt/retrieval` | routing, rerank, DOS, RAPTOR, budgets, `/galaxy` |
| U1 UI | `folio/ui` | `folio/wt/ui` | `web/` (plan 04) |

Waves: B0+B2, then B1+B3a, then B3b+U1. All branches start from
`folio/integration`. Work only inside your own worktree. Never `git checkout`
another branch, never merge, never push, never touch another worktree.

## File ownership

| Paths | Owner |
|---|---|
| `docker-compose*.yml`, `docker/`, `Dockerfile*`, `.dockerignore`, `deploy/`, `Makefile`, `.github/`, `.env.example`, `folio/db/**`, `migrations/`, `folio/worker.py`, `folio/api/routers/health.py`, `docs/VM_RUNBOOK.md`, `tests/infra/**` | B0 |
| `folio/eval/**`, `folio/api/routers/eval.py`, `tests/eval/**`, `scripts/eval/**` | B2 |
| `folio/ingest/**`, `folio/api/routers/books.py`, `folio/api/routers/search.py`, `tests/ingest/**`, `scripts/ingest/**` | B1 |
| `folio/reader/**`, `folio/api/routers/ask.py`, `folio/mcp_server/**`, `tests/reader/**` | B3a |
| `folio/retrieval/**`, `folio/api/routers/galaxy.py`, `tests/retrieval/**`, `notebooks/**` | B3b |
| `web/**` | U1 |
| `pyproject.toml`, `folio/contracts.py`, `folio/api/app.py`, `README.md`, `.gitignore`, `.gitattributes`, this file, `docs/plans/**` | orchestrator only |
| `docs/progress/<your-agent>.md`, `folio/<your-area>/NEEDS.md` | that agent |

Everything not listed is read-only. Need a change outside your paths (a new
dependency, a contract field, a shared helper)? Write it under "Needs from
orchestrator" in your progress file and carry on with what you can (a local
subclass or adapter in your own folder is fine meanwhile).

**New dependencies:** list them pinned in `folio/<your-area>/NEEDS.md` (B0: in
your progress file). Install them into your own venv. The orchestrator moves
them into `pyproject.toml` at merge. Heavy ML deps (torch, sentence-transformers,
umap) go in an optional group and are imported lazily inside functions, never at
module import time of anything the API process loads.

## Already wired (do not re-wire)

- `folio/contracts.py`: `Book`, `Chapter`, `Chunk`, `Hit`, `BookHit`, `Evidence`,
  `Answer`, `MethodConfig`, `RetrievalResult`, `Retriever`/`Reader` protocols,
  the `/ask` SSE event models and `AskRequest`. Code against these.
  - `Retriever.retrieve(question, method, book_id=None) -> RetrievalResult`
  - `Reader.answer(question, evidence, options=None) -> Answer`
  - Evidence ids are `E1..En`, assigned **by a counter in prompt order**. (F1 had
    a bug where every hit got `E1`; test with fakes returning several hits.)
- **`Book.id` = the Gutenberg id** (every library book comes from Gutenberg). So
  gold Gutenberg ids from NarrativeQA/QuALITY map to `Book.id` by identity; no
  lookup table.
- `folio/api/app.py` includes every router: `health` (no prefix), `books`
  (prefix `/books`), `search`, `ask`, `eval` (prefix `/eval`), `galaxy`. Fill your
  own router module only.
- Tests: `tests/<area>/`, `--import-mode=importlib` (same test file names in two
  folders are fine). Run from the worktree root: `.venv/Scripts/python -m pytest`.

## Runtime isolation

- Own venv per worktree: `uv venv .venv` then
  `uv pip install --python .venv -e . pytest==8.3.5` plus your NEEDS. The network
  here corrupts downloads: set `UV_HTTP_RETRIES=10` and retry the command; it
  usually succeeds on the 2nd-4th try.
- Ports and compose project names (only if you need a server):
  B0 8100 / `folio-infra`, B2 8101 / `folio-eval`, B1 8102 + Qdrant 6340 /
  `folio-ingest`, B3a 8103 / `folio-reader`, B3b 8104 + Qdrant 6341 /
  `folio-retrieval`, U1 3040 (was 3010). Taken on this PC, never use: 80, 3000, 3002, 3010, 5433,
  8000-8030, 12000-12500.
- Git Bash: prefix `docker compose exec` with `MSYS_NO_PATHCONV=1`.
- Never `source` a `.env`; load with python-dotenv inside a process.
- Data downloads on this PC: at most the small fixtures you need (a few
  Gutenberg books, a few dataset rows). Commit small fixtures under
  `tests/<area>/fixtures/`. Anything bigger is `DEFERRED-VM`.

## Hard rules

- No live network calls in tests (Gutenberg, Hugging Face, `claude`, Qdrant
  cloud). Use fixtures, fakes, an in-memory Qdrant (`QdrantClient(":memory:")`)
  or a skip marker for integration tests that need a running service.
- Retrieval methods are configs (`MethodConfig`), not code forks.
- Methods are compared at equal token budgets only.
- No secrets in the repo. This repo is **public**.
- Never name a folder after a dependency (`mcp/`, `qdrant/` ...): it shadows the
  package. Use `mcp_server/` etc.
- Keep ad-hoc scripts out of `test_*.py` names.
- Torch/model code never loads in the web process at import.

## LLM calls: Claude headless

No API key. The `claude` CLI runs headless on the subscription, as a subprocess.
Reference (read, reimplement generic parts, copy nothing domain-specific):
`C:/Users/iyino/Videos/F1-project/wt/integration/backend/api/assistant/llm.py`
(most complete: streaming, effort, safe mode, error classes, `FakeRunner`) and
`C:/Users/iyino/Videos/stock-index-project/services/rag-pipeline/rag_pipeline/claude_headless.py`
+ `langchain_adapter.py`.

- argv: `claude -p --output-format json --json-schema '<inline>' --model <full id>
  --append-system-prompt '<text>' --tools "" --no-session-persistence
  --disable-slash-commands --safe-mode [--effort low]`; prompt on stdin; cwd an
  empty temp dir. Streaming: `--output-format stream-json --verbose
  --include-partial-messages`. `structured_output` holds the parsed JSON.
- Never `--bare`. On Windows resolve the real `claude.exe` behind the npm shim.
- Errors: rate limit (backoff), auth expired (never retry), bad JSON (retry
  once), timeout (retry once).
- Verify flags against `claude --help` (CLI 2.1.305 here) before relying on them.
- In Docker: image installs the CLI via npm (pinned), host `~/.claude` mounted,
  `CLAUDE_CONFIG_DIR` set. Only the container that calls Claude needs it.
- **Live calls cost the user's subscription: at most 5 per phase.** Tests use a
  fake runner.

## Deferred: needs the Oracle VM

Full corpus download, embedding 500-5,000 books, synopsis generation, dataset
downloads beyond fixtures, real eval runs, arm64 runtime checks. Build the code
paths and tests, write the exact commands into your progress file under
`DEFERRED-VM` (B0 collects them into `docs/VM_RUNBOOK.md`), and move on.

## Phase protocol

1. Do exactly one phase (the orchestrator names it), then stop.
2. Commit on your branch in small commits. **No Claude co-author or attribution
   lines in commit messages.**
3. Update `docs/progress/<agent>.md`: phase, status, commits, files touched,
   test result (counts), DEFERRED-VM items, open questions, "Needs from orchestrator".
4. Your final message is the report: the same content, short.
5. Before the next phase, the orchestrator tells you to `git rebase folio/integration`.

Test baseline on `folio/integration` at scaffold: 2 passed. Your phase must not
add failures.

## Wave: uploads (2026-12-01)

Plan: `docs/plans/05_UPLOADS.md` (wins over everything above where they disagree, for this wave only). Types: `folio/contracts.py`
section "Session uploads", already written by the orchestrator.

| Agent | Branch | Worktree | Scope |
|---|---|---|---|
| UPA backend | `folio/uploads-api` | `folio/wt/uploads-api` | sessions, `/session` and `/uploads` routes, owner filter in retrieval/search/ask/routing/paper fetches, URL guard, extraction, Celery upload task and purge, caps, DB migration `0003_uploads`, compose/nginx/Dockerfile/env changes, backend tests, the API section of `docs/GUIDE.md` |
| UPW web | `folio/uploads-web` | `folio/wt/uploads-web` | `web/**` only: My uploads page, Ask scope, picker, rate-limit notice, mock API, Playwright; the page table of `docs/GUIDE.md` |

Ownership for this wave: UPA owns every path outside `web/**` except the orchestrator files below; UPW owns
`web/**`. Orchestrator only: `folio/contracts.py`, `docs/ORCHESTRATION.md`, `docs/plans/**`, `pyproject.toml` dependency lines (UPA may add `pypdf`), the wheelhouse.
Need a contract change? Write it under "Needs from orchestrator" in `docs/progress/<agent>.md` and carry on with
a stub; do not edit the contract.

Rules: both branches start from `folio/integration` at the commit that added this section. Work only inside your
worktree. Commit often on your own branch with plain messages and **no Co-Authored-By or any Claude attribution
line**. Never merge, push, rebase onto another branch, or touch another worktree. Never use `--no-verify`.
Never run `docker compose` against the live stacks (`-p folio`, `-p paperlens`) and never touch other compose
projects (firecrawl, stock-index). No network calls in tests; no Claude calls at all (FakeRunner only).
Before you report done: `PYTHONPATH=. ../../.venv/Scripts/python -m pytest` (run from your worktree; check `folio.__file__` points into it) and `cd web && pnpm install --offline && pnpm typecheck && pnpm test:e2e` all pass, lint is clean, and `docs/progress/<agent>.md` lists what was built, what
was not, every deviation, and anything the orchestrator must do (dependencies, env, migration order).

## Wave: UI v2 (2026-12-01)

Docs: `docs/plans/ui-v2/UI_INTEGRATION_GUIDE.md` (what to build), `docs/plans/ui-v2/UI_KITS_PLAYBOOK.md` (which kit
does which job), `docs/plans/ui-v2/SCREENS.md` (wireframes), `docs/plans/04_FOLIO_BOOKS_RAG_UI.md` (stack and pages,
still the source of truth), `docs/CONTROL_ROOM_UI.md` (the current design system). Where they conflict, the
decisions below win.

### Orchestrator decisions for this wave
1. **Wireframes are not exported yet** (`screens/` is empty and no Stitch zip is in Downloads; the user has been
   asked). Build from the guide and plan 04 now. Keep regions and labels easy to reorder; a short alignment pass
   follows when the wireframes arrive.
2. **Control Room stays the base**: tokens, fonts, sidebar shell, dark default, the beta banner. Kits are restyled
   to these tokens; flat fills, no gradients, glow or colour washes.
3. **Accent (most specific doc wins, SCREENS.md):** burnt orange only on the primary action and active citations
   (plus live progress such as the nav bar and orbs). Links and focus rings stay neutral (text primary), as in
   CONTROL_ROOM_UI.
4. **Kits:** Astryx: pin an exact version; try `astryx build`/`astryx template` at most twice; if it will not
   install or run (it failed on this network before), build the layout by hand to the same structure and record
   that in your progress file. Never use Astryx charts (ECharts stays). React Bits, Watermelon UI and Coconut UI:
   copy source into `components/effects/`, `components/sections/`, `components/ui/` (as the playbook says), restyle
   with tokens, and record each copied component's source URL and licence in your progress file. If a kit's site
   or CLI cannot be reached, write the equivalent component by hand and record it. No new runtime packages: the
   orchestrator already added `@axe-core/playwright` (dev); 3D uses the installed deck.gl (OrbitView). Need another
   package? Write it under "Needs from orchestrator" and continue without it.
5. **Keep everything that exists:** My uploads, Ask scope, rate-limit notice, beta banner, mock API, all current
   e2e tests (update selectors only when the UI changes, never delete coverage).
6. **Tests:** Playwright at 1440 px and 390 px for every page you own, `@axe-core/playwright` on each (no serious or
   critical violations), reduced-motion respected. The orchestrator runs Lighthouse and the screenshot and Portfolio
   handoff after the merge; agents do not touch the Portfolio repo or Firecrawl.

| Agent | Branch | Worktree | Scope |
|---|---|---|---|
| V1 ask+reader | `folio/ui2-ask` | `folio/wt/ui2-ask` | Ask page (live trace with orb states, routing cards, passage cards with scores, streamed answer, citations, method switcher side by side, example questions, copy with citations, shareable URL per question, honest not-found, cost and latency), Reader, Books, My uploads restyle, the shared kit foundation (`components/ui/**` cards and buttons, `components/effects/**`), Sidebar, `app/globals.css`, `app/layout.tsx`, `lib/**` |
| V2 galaxy+board | `folio/ui2-galaxy` | `folio/wt/ui2-galaxy` | Galaxy (hover, search fly-to, benchmark toggle, optional 3D point cloud with deck.gl, static mobile fallback), Leaderboard (sortable, failure filter, open trace, headline cards, tables become cards under 640 px), About (Watermelon sections), `components/sections/**`, components used only by those pages |

Ownership: V1 owns the paths in its row plus `web/e2e/**` files it creates or already covering its pages; V2 owns
`web/app/galaxy/**`, `web/app/eval/**`, `web/app/about/**`, `web/components/sections/**`, components used only by its
pages, and its own new e2e files. V2 puts page styles in files next to its pages (`app/<page>/*.css` or CSS modules),
not in `globals.css`; for a shared primitive it needs from `components/ui/`, it writes the need in its progress file
and uses a local version. Mock: both may edit `web/lib/mock/**` and `web/app/mock/**` for their own routes only
(V2: `/galaxy`, `/eval/*`); keep those edits small and separate. Orchestrator only: `package.json`,
`pnpm-lock.yaml`, `docs/ORCHESTRATION.md`, `docs/plans/**`, `folio/contracts.py`, everything outside `web/`
except `docs/progress/<agent>.md`.

Rules as in the uploads wave: work only in your worktree, commit often with plain messages and no Co-Authored-By
or Claude attribution, never merge/push/rebase or touch another worktree, never touch the live stacks, the Portfolio
repo, Firecrawl or other compose projects, no network in tests. Done = `pnpm install --offline && pnpm typecheck &&
pnpm test:e2e` (from `web/` in your worktree, `PW_CHANNEL=msedge`) all pass, plus
`PYTHONPATH=. ../../.venv/Scripts/python -m pytest tests/api/test_contract.py` from the worktree root, and
`docs/progress/<agent>.md` lists what was built, what was not, deviations, kit sources and licences, and needs.
