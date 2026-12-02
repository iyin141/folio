# Folio: VM takeover guide

For the agent that takes Folio over on the Oracle VM. Read all of it before running anything. Start only when
`go.md` exists at the repository root on branch `folio/integration`: the PC agent writes it last, when all PC work is
done (it holds the word `go`, a timestamp, the branch head and what is live). `docs/GO` is an older copy of the same
signal. Lighthouse results from the PC are in `docs/LIGHTHOUSE_2026-12-02.md`; re-run them on the VM after the data
load.

## 1. Where things stand (PC work is finished)

Built, merged into `folio/integration` and pushed to https://github.com/iyin141/folio:

- **Backend:** Gutenberg ingest (through a self-hosted Firecrawl when `FIRECRAWL_BASE_URL` is set, else the
  pglaf mirror), chapters and chunks, Qdrant hybrid index (dense vectors from the OpenAI embeddings API through LangChain + local BM25 sparse, RRF; plan 06), two-stage book
  routing, MiniLM rerank (or a Haiku LLM rerank, `FOLIO_RERANK_MODEL=claude`), token budgets, a Claude reader called headless (`claude -p`, Haiku, JSON schema), LangGraph
  ask pipeline, `/ask` over SSE, eval harness for NarrativeQA and QuALITY, leaderboard, galaxy endpoint, MCP server.
- **Session uploads:** anonymous expiring sessions (cookie `folio_sid`), private file and link uploads, URL guard
  against private addresses, per-session (20) and global (300) daily Claude caps, hourly purge (Celery beat).
  Spec: `docs/plans/05_UPLOADS.md`. Migration `0003_uploads`.
- **UI v2:** Control Room design, Ask live trace, method compare, share/copy, Reader, Books, My uploads, Galaxy
  (2D/3D), Leaderboard, About. Aligned to the Stitch wireframes in `docs/plans/ui-v2/screens/`.
- **Checked on the PC (2026-12-01/02):** 245 Python tests passed (1 skipped); web e2e passed; a live test of the
  upload flow passed 26 of 26 against the running stack.

Not done (this is your job): everything that needs real data at scale. The PC only had 14 books.

## 2. Rules

- The VM is shared (F1 app, video pipeline, Firecrawl in `~/Local-firecrawl`, other stacks). Never stop, restart or
  reconfigure anything that is not Folio. Check free ports first (`ss -ltnp`, `docker ps`) and set Folio's host
  ports in `.env` (`NGINX_PORT`, `QDRANT_PORT`, `LANGFUSE_PORT`) to free ones.
- Memory is tight (24 GB shared, arm64). Keep compose `mem_limit`s; run one heavy job at a time.
- Claude runs on the user's subscription. Set `CLAUDE_HOST_DIR=/home/ubuntu/.claude` in `.env`. Reader eval is capped
  by a user decision: 200 NarrativeQA + 200 QuALITY questions per method, 4k budget, model `claude-haiku-5-5`. Never
  exceed it. Stop all Claude work at 98% of the 5-hour usage window.
- Embeddings come from the hosted API only (plan 06, user decision 2026-12-02): no GPU notebook, no local dense
  model on the VM. `OPENAI_API_KEY` in `.env` is the user's key; never print it.
- Synopses come from Claude Haiku through the headless runner (user decision 2026-12-02), written once.
- Haiku only: every Claude call uses `claude-haiku-5-5`; the runner refuses any other model. Never switch model on an
  error or a rate limit.
- Do not expose Folio publicly (no nginx vhost, no domain, no open firewall port) until the user says so. Use an
  SSH tunnel to look at it. Uploads and the Claude cap exist so it can be public later, but that is the user's call.
- Commits: plain messages, no Co-Authored-By or any Claude attribution. Push only `folio/*` branches, never `main`,
  never force-push, never tags.
- Never print or commit secrets (`.env` stays git-ignored).

## 3. Get the code and start

```bash
ssh -i ~/.ssh/oracle_f1.key ubuntu@140.245.40.75
git clone -b folio/integration https://github.com/iyin141/folio.git ~/folio   # or: cd ~/folio && git pull
cat ~/folio/docs/GO
```

Then follow `docs/VM_RUNBOOK.md` steps 0 to 7 (clone, env, build, migrate, health, backups, Langfuse). Changes since
the runbook was written, apply them as you go:

- **Images:** `api` now runs from the worker image (it calls the Claude CLI in-process for `/ask`); compose builds
  `folio-worker:local` once for both. The Claude CLI is installed in its own build stage (`claude-cli`), so code
  changes do not re-download it.
- **Migration:** `alembic upgrade head` must reach `0003` (uploads table, `books.owner`, `books.uploaded`).
- **Worker:** queues `ingest,embed,eval,uploads` with Celery beat (`-B`). Run exactly ONE worker replica.
- **Firecrawl:** set `FIRECRAWL_BASE_URL` to the VM's Firecrawl as reachable from the containers (check its port in
  `~/Local-firecrawl` compose; containers reach the host through `host.docker.internal`, which compose maps with
  `extra_hosts: host-gateway`). Leave it empty to disable link uploads. Do not change the Firecrawl stack itself.
- **Models:** only the BM25 files are local now: `python -m folio.ingest.hf_fetch /app/data/models/fastembed Qdrant/bm25`,
  and the reranker with `python -m folio.retrieval.rerank fetch minilm /app/data/models`. Dense vectors come from the
  API (`FOLIO_EMBEDDINGS=api`, the default; `EMBEDDINGS_MODEL=text-embedding-3-small`).
- **Qdrant `owner` index:** created without waiting (a blocking create timed out on a big collection).

Pass for this section: `curl -s localhost:$NGINX_PORT/api/health` returns `{"status":"ok"}` and `/api/session`
sets a `folio_sid` cookie.

## 4. Data and evals (runbook steps 8 to 14, in order)

1. **Step 8:** eval datasets, Gutendex ranking, BM25 files, a 20-book cost check, then the ingest (resumable,
   1 req/s). Needs `OPENAI_API_KEY`; without it, stop and ask the user.
2. **Step 9:** the full corpus is the same ingest with a larger N. No GPU notebook, no snapshot restore.
3. **Step 10:** synopses (`python -m folio.retrieval.synopsis`, Haiku, resumable), then the books collection
   (`python -m folio.retrieval.routing /app/data/ingest --synopses ...`), and the no-LLM ablation.
4. **Step 11:** galaxy (`galaxy.json`). The Galaxy page is empty until this exists.
5. **Step 12:** reranker fetch and CPU benchmark; keep `FOLIO_RERANK_MODEL=minilm` unless the numbers say otherwise.
6. **Step 13:** eval runs: retrieval-only rows first (no Claude), sampled rerank rows (capped at 200 questions when
   `FOLIO_RERANK_MODEL=claude`), then reader rows within the
   200 + 200 cap.
7. **Step 14:** leaderboard. The Leaderboard page is empty until this exists.

Each runbook step has a "Pass:" line; record the result of every one.

## 5. Screenshots and Portfolio handoff (after section 4 passes)

Follow `C:/Users/iyino/Videos/Portfolio/docs/PROJECT_INTAKE_SPEC.md` (on the PC; the essentials are here).

- **Pages and names:** every page in `docs/plans/ui-v2/SCREENS.md` at 1440 px and 390 px, full page, PNG:
  `ask`, `reader`, `library-galaxy`, `leaderboard` → `<page>-desktop.png` and `<page>-mobile.png` (the wireframe
  "folio-ask-mobile" is `ask-mobile.png`). Under 400 KB each (a WebP copy is welcome).
- **Ask with a real answer:** open a share link so the page runs a question on load, for example
  `/?q=How%20does%20Jonathan%20Harker%20realise%20he%20is%20a%20prisoner%3F&book=345`, and wait until the answer has
  finished streaming. Reader: `/books/345?start=...&end=...` from one of its citations.
- **Tools, in order of preference:**
  1. The VM Firecrawl's screenshot endpoint (`POST /fire-crawl/v1/scrape/screenshot`, see the video pipeline's
     `docs/update-14-vm-portal-email/07-vm-deployed/RUNBOOK.md`). Its guard refuses private addresses, so it can only
     capture a URL that resolves publicly; if Folio is not public, use tool 2.
  2. `scripts/portfolio/camoufox_shots.js`: drives Camoufox directly inside the camoufox service container (see the
     header for the jobs file format). Known quirks it already handles: Camoufox rejects Playwright viewport calls, so
     the window size is set at launch; Firefox will not open a window narrower than 500 px, so phone widths load the
     app inside a 390 px iframe.
  Never upload screenshots to a third-party service. Never capture secrets, emails or other people's data.
- **Case study:** `docs/portfolio/case-study.md` is drafted from PC facts. Update it with what the VM produced (corpus
  size, eval numbers), and for every number say how it was measured. Write `docs/portfolio/meta.json`:
  `slug` "folio", `title` "Folio", `summary` (one line), `status` "in progress", `year` 2026, `tags`
  ["AI", "Backend", "Full-stack"], `stack` (list), `links` {"repo": "https://github.com/iyin141/folio"},
  `featured` false, `cover` (a desktop screenshot file name), plus the Portfolio schema's `order` 5 and `draft` false.
- **Delivery:** put the PNGs in `docs/portfolio/screens/`, commit on `folio/integration`, push. The Portfolio repo
  lives on the PC; the PC side copies `docs/portfolio/*` into `Portfolio/content/projects/folio/`,
  `Portfolio/public/projects/folio/` and the Stitch screens (`docs/plans/ui-v2/screens/`) into
  `Portfolio/design/projects/folio/`, uncommitted (the user has unrelated uncommitted edits on Portfolio `main`), and
  writes `Portfolio/docs/progress/intake-folio.md`.
- Never mention "Nexvia". Never include or link the stock-index project.

## 6. Finish

Write `docs/VM_RESULTS_<YYYY-MM-DD>.md`: every runbook step with its Pass result, eval numbers, what failed and why,
what needs the user (Kaggle/Colab, going public). Commit and push it, then report to the user in plain sentences.
