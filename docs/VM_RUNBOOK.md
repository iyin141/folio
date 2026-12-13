# Folio VM runbook (Oracle VM, arm64, 4 cores, 24 GB, shared with other apps)

Ordered steps, run top to bottom. Each ends with a **Pass:** line; do not continue until it holds.
Conventions: `dc` = `docker compose` (`alias dc='docker compose'`), run from the repo root. `make` targets are in the `Makefile`.
Never paste `.env` values into chats or logs. No `ANTHROPIC_API_KEY` anywhere: the reader is `claude -p` on the logged-in subscription.

---

## 0. Before you touch anything

The VM runs other apps. Find what already listens on 80, 3100, 6333:

```bash
sudo ss -ltnp | grep -E ':(80|3100|6333)\b' || echo none
```

Pass: either `none`, or you picked free values for `NGINX_PORT`, `LANGFUSE_PORT`, `QDRANT_PORT` in step 2.

## 1. Clone

```bash
cd ~ && git clone https://github.com/<owner>/folio.git && cd folio
git checkout <release-branch>
```

Pass: `git status --short` prints nothing and `ls docker-compose.yml Makefile .env.example` lists all three.

## 2. Environment

```bash
cp .env.example .env && chmod 600 .env
openssl rand -hex 24      # POSTGRES_PASSWORD (url-safe); put the same value inside DATABASE_URL
openssl rand -hex 32      # LANGFUSE_NEXTAUTH_SECRET, run again for LANGFUSE_SALT
stat -c %u ~/.claude      # the container user must match: if this prints anything but 1000 (the shared VM prints 1001), set APP_UID to it in .env and rebuild
```

Edit `.env`: `POSTGRES_PASSWORD`, `DATABASE_URL`, `LANGFUSE_NEXTAUTH_SECRET`, `LANGFUSE_SALT`, `CLAUDE_HOST_DIR`, ports from step 0,
`COMPOSE_PROJECT_NAME=folio`, and `OPENAI_API_KEY` (the user's key; dense embeddings come from the API, plan 06, and nothing is
embedded without it). Keep every value on its own line: Compose reads `KEY=   # text` as the value `# text`. Leave `LANGFUSE_PUBLIC_KEY`/`LANGFUSE_SECRET_KEY` empty until step 7.

Pass: `dc config -q` prints nothing (exit 0); `claude --version` works on the host and `~/.claude` shows a logged-in session (`claude -p "say ok"`).

## 3. Build and start

```bash
dc up -d --build          # first build on arm64 takes several minutes (the image installs the ingest, eval and galaxy extras)
```

The UI (`web`) is a normal service. Optional profile: `--profile local-llm` (ollama).

Pass: `dc ps` shows every service `healthy` (api, worker, web, qdrant, postgres, pgbackup, redis, langfuse, nginx) within ~3 min.

## 4. Migrate the database

```bash
make migrate              # = dc run --rm api alembic upgrade head
dc exec postgres psql -U folio -d folio -c '\dt'
```

Pass: `\dt` lists `book_texts, books, chapters, eval_results, eval_runs, ingest_jobs, alembic_version`; and
`dc exec postgres psql -U folio -l | grep -c langfuse` prints `1`.

## 5. Health

```bash
curl -s http://localhost:${NGINX_PORT:-80}/api/health           # {"status":"ok"}
curl -s http://localhost:${NGINX_PORT:-80}/api/metrics | head -3 # Prometheus text
dc exec worker claude --version                                  # pinned CLI inside the worker
dc exec worker celery -A folio.worker inspect ping               # pong
```

Pass: health prints `{"status":"ok"}`, metrics starts with `# HELP`, `claude --version` prints `2.1.305`, celery answers `pong`.

## 6. Backups

The `pgbackup` sidecar writes `folio-YYYY-MM-DD.dump` and `langfuse-YYYY-MM-DD.dump` to the `pg_backups` volume at 03:00 UTC, 7 days kept.

```bash
dc exec pgbackup sh -c 'pg_dump -Fc folio > /backups/folio-manual.dump && ls -l /backups'     # on-demand check
# restore into an empty folio DB:
dc exec -T pgbackup sh -c 'pg_restore -d folio --clean --if-exists /backups/folio-manual.dump'
```

Pass: the dump file is non-empty and `pg_restore --list /backups/folio-manual.dump | head -3` prints a table of contents.

## 7. Langfuse (optional tracing)

Open `http://localhost:${LANGFUSE_PORT:-3100}` (tunnel with `ssh -L 3100:127.0.0.1:3100 vm`), create the first user and a project,
copy the project keys into `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` in `.env`, then `dc up -d api worker`.

Pass: the Langfuse UI loads and `curl -s http://127.0.0.1:${LANGFUSE_PORT:-3100}/api/public/health` returns `{"status":"OK"...}`.

---

## 8. Data plumbing and ingest (fetch + API embedding, 20 books first)

Shorthand for this and the next sections (repo root, `.env` loaded by compose):

```bash
alias wk='docker compose run --rm worker'
vcp() { docker run --rm -v ${COMPOSE_PROJECT_NAME:-folio}_app_data:/d -v "$PWD":/in alpine sh -c "mkdir -p /d/$2 && cp -r /in/$1 /d/$2/"; }   # host path -> worker volume (/app/data/...)
Q=http://qdrant:6333
```

The image installs the `ingest`, `eval` and `galaxy` extras, and `api` and `worker` share one volume (`app_data`) at `/app/data`
(galaxy file, models, RAPTOR trees); `x-app-env` in `docker-compose.yml` points the `FOLIO_*` paths at it. `data/...` below means `/app/data/...`.

```bash
# 8.1 evaluation datasets (their gold Gutenberg ids decide which books are required)
wk python -c "from folio.eval.datasets.narrativeqa import download_narrativeqa as d; d('data/eval')"
wk python -c "from folio.eval.datasets.quality import download_quality as d; d('data/eval')"
wk python -m folio.eval.cli --method hybrid --dataset narrativeqa,quality --dry-run
# 8.2 popularity ranking: Gutendex JSON API (download_count), written as `id,downloads` lines. No gutenberg.org HTML is crawled.
wk python -m folio.ingest.gutenberg downloads --n 6000 --out data/downloads.csv
# 8.3 BM25 files (small, no neural model; the sparse side stays local). Dense vectors come from the embeddings API.
wk python -m folio.ingest.hf_fetch data/models/fastembed Qdrant/bm25
# 8.4 measure cost on 20 books first: compare the tokens the provider's usage page shows with section 5 of plan 06
# (with --eval-cache, --smoke takes every book the evals need, 263 on the VM run, not 20; the VM Firecrawl is broken, so add
#  -e FIRECRAWL_BASE_URL= to the worker command, or export it, to fetch from the Gutenberg mirror directly)
make ingest N=0 INGEST_ARGS="--smoke --eval-cache data/eval --root data/ingest --qdrant-url $Q --model-cache data/models/fastembed"
# 8.5 the corpus: required eval books first, then English top-N by downloads (resumable; 1 request/s to the mirror)
make ingest N=500 INGEST_ARGS="--eval-cache data/eval --downloads data/downloads.csv --root data/ingest --qdrant-url $Q --model-cache data/models/fastembed"
```

Fetch the MiniLM reranker now (`wk python -m folio.retrieval.rerank fetch minilm data/models`, the first line of step 12): `/ask` fails until it is on disk.

Each text is embedded once: ingest stores the vectors in Qdrant, a re-run skips unchanged books (`unchanged`), and query vectors
are cached in `data/emb_cache`. Every point carries `emb_model`; a collection built with another model or size fails loudly.

Pass: 8.1 dry run prints `questions=<number>` (not `?`) for both datasets; 8.2 prints `wrote 6000 rows` (a few fewer is fine);
8.5 ends with a JSON line `{"indexed": N, ..., "failed": 0}` and exit 0, and

```bash
dc exec postgres psql -U folio -d folio -c "select count(*), sum(n_chunks) from books where ingest_status='ingested'"
curl -s http://127.0.0.1:${QDRANT_PORT:-6333}/collections/chunks | grep -o '"points_count":[0-9]*'
```

show the same chunk total; `curl -s http://127.0.0.1:${QDRANT_PORT:-6333}/collections/chunks | grep -o '"size":[0-9]*'` shows the API
dimension (1536 for text-embedding-3-small, or `EMBEDDINGS_DIM`). Re-running 8.5 reports `unchanged`, not `indexed`. With `DATABASE_URL` set (compose) books, chapters and the cleaned
text go to Postgres (`books`, `chapters`, `book_texts`); without it they go to JSON files under `--root`.

## 9. Full corpus

Same command as 8.5 with a larger `N` (the plan's corpus is about 750 books: the eval books plus the top 500). There is no GPU
notebook, no `--gpu` and no snapshot restore any more (plan 06): the embeddings API does the heavy work, the VM only tokenises
for BM25. Watch the provider's usage page against the estimate in plan 06 section 5 (about 85M tokens for 750 books).

Pass: as 8.5.

## 10. Books collection and synopses

Synopses come from Claude Haiku through the headless runner (user decision 2026-12-02; one call per book, about 200 tokens,
written once to `data/synopses.jsonl`, resumable). It stops on a rate limit; stop it yourself at 98% of the 5-hour usage window and
rerun later. Leave out `--synopses` for the no-LLM fallback (title, author, subjects, opening text).

```bash
wk python -m folio.retrieval.synopsis data/ingest data/synopses.jsonl --max 20    # check a few, then run again without --max
# 10.1 books collection (needs the chunks collection and the books table). --eval-cache marks each book narrativeqa | quality | none
wk python -m folio.retrieval.routing data/ingest --synopses data/synopses.jsonl --eval-cache data/eval --qdrant-url $Q
# 10.2 no-LLM synopsis ablation: same books, no --synopses (title + author + subjects + opening text), own collection
wk python -m folio.retrieval.routing data/ingest --eval-cache data/eval --collection books_nollm --qdrant-url $Q
```

Pass: each command prints `<N> books indexed in <collection>` (N = books in Postgres) and `curl -s http://127.0.0.1:${QDRANT_PORT:-6333}/collections/books | grep -o '"points_count":[0-9]*'` equals N; the same for `books_nollm` after 10.2. `/api/galaxy` colours use the `benchmark` payload (step 11).

## 11. Galaxy

```bash
wk python -m folio.retrieval.galaxy_build --out data/galaxy.json --ingest-dir data/ingest --qdrant-url $Q    # --reducer pca without umap
```

Pass: it finishes without error and `curl -s http://localhost:${NGINX_PORT:-80}/api/galaxy | head -c 200` returns JSON with non-empty `points` (`b` is 0, 1 NarrativeQA or 2 QuALITY)
(the API reads `FOLIO_GALAXY_FILE`, `/app/data/galaxy.json` in compose, on the shared volume).

## 12. Rerankers: fetch and benchmark

```bash
wk python -m folio.retrieval.rerank fetch minilm data/models && wk python -m folio.retrieval.rerank fetch bge-m3 data/models
wk python -m folio.retrieval.rerank bench data/models minilm bge-m3
```

Pass: `bench` prints JSON with `median_s` for both models. This PC measured MiniLM at 2.9 s/query; bge-m3 is estimated at 80-100 s/query. Keep
`FOLIO_RERANK_MODEL=minilm` unless the arm64 numbers say otherwise. `FOLIO_RERANK_MODEL=claude` is the hosted option (Haiku orders
the candidates, one Claude call per query; OpenAI has no rerank API). It spends subscription usage, so `folio.eval.cli` caps every
run at 200 questions when it is set. Compose sets `FOLIO_RERANK_DIR=/app/data/models` for api and worker.

## 13. Eval runs

Reader: `claude -p`, `claude-haiku-5-5` (set by `make eval`), at most 200 questions per dataset per method, 4k budget only. Retrieval metrics
(routing@k, recall proxy@k) run on whole sets at 2k/4k/8k with no LLM. The real retrievers load on the first non-dry run; `--method` and `--dataset`
take a comma list or `all`.

```bash
make eval METHOD=all DATASET=all BUDGET=all EVAL_ARGS="--reader --reader-name claude --dry-run"
# 13.1 retrieval only, full sets, cheap rows first
make eval METHOD=bm25,dense,hybrid DATASET=all BUDGET=all
# 13.2 rerank rows cost ~3 s/query on a PC and 7 to 12 s/query on the VM: sample them, plan about 1 hour per 200 questions, or add --no-deep-recall
make eval METHOD=hybrid-rerank,two-stage,two-stage-dos,raptor,oracle-book DATASET=all BUDGET=all EVAL_ARGS="--limit 1000"
# 13.3 reader runs (the leaderboard merges them with the retrieval-only runs above, so order does not matter): 8 methods x 2 datasets x 200 questions
make eval METHOD=all DATASET=all BUDGET=4k EVAL_ARGS="--reader --reader-name claude --limit 200"
# 13.4 no-LLM synopsis ablation (needs 10.2); shows as the row `two-stage-nollm`, not part of `--method all`
make eval METHOD=two-stage-nollm DATASET=all BUDGET=4k
```

Every run also does a second, untrimmed top-50 retrieval per question for recall@20/@50 (about 2x retrieval time; `--no-deep-recall` skips it and the curve stops near @10).

Pass: the dry run ends `expected reader calls: 3200`; each run prints `<run-id>: n=... reader_n=... route@1=... recall=...`, with `reader_n=200` in 13.3
and `0` elsewhere, and no `Traceback`. Results are in Postgres:
`curl -s http://localhost:${NGINX_PORT:-80}/api/eval/runs | python3 -c "import json,sys; print(len(json.load(sys.stdin)))"` prints the number of runs you made.
13.3 is about 3,200 `claude -p` calls (roughly 5 hours). It stops when the subscription limit hits; rerun the missing (method, dataset) pairs later.

## 14. Leaderboard

```bash
make leaderboard LB_ARGS="--budget 4k --md data/leaderboard.md --json data/leaderboard.json"
dc run --rm worker cat data/leaderboard.md
```

Pass: the Markdown table has one row per method from step 13 with `mean (lo-hi)` cells, and no `n/a` in the routing, recall and F1 columns for
methods that ran with a reader; `data/leaderboard.json` parses (`dc run --rm worker python -m json.tool data/leaderboard.json | head`).

---

## Teardown / rollback

```bash
dc down                   # keeps volumes; add -v only to wipe data (qdrant, postgres, redis)
```

Never run `dc down -v` on a VM where `pg_backups` has the only copy you need: it lives in a named volume of the same project.

## 15. Deploying from GitHub Actions

`.github/workflows/deploy-to-vm.yaml` redeploys Folio when the `folio/release` branch is pushed, or by hand from the Actions tab. Pushing any other branch never deploys.

```bash
git push origin folio/integration:folio/release
```

On the VM it stops before changing anything if `~/folio` has local edits to tracked files or no `.env`. Otherwise it fast-forwards `~/folio` to `folio/release`, builds (a failed build leaves the running stack alone), runs `docker compose up -d` and `alembic upgrade head`, and checks `/api/health` and `/` on `NGINX_PORT` from `.env`. The `restore` and `local-llm` profiles are not started.

Repository secrets: `VM_HOST`, `VM_USER`, `SSH_PRIVATE_KEY`, and optionally `VM_SSH_PORT` (default 22) and `DEPLOY_KNOWN_HOSTS` (the VM's host key line; without it the workflow reads the key with `ssh-keyscan`).
