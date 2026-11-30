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
stat -c %u ~/.claude      # must print 1000 (the container user); CLAUDE_HOST_DIR=/home/ubuntu/.claude
```

Edit `.env`: `POSTGRES_PASSWORD`, `DATABASE_URL`, `LANGFUSE_NEXTAUTH_SECRET`, `LANGFUSE_SALT`, `CLAUDE_HOST_DIR`, ports from step 0,
`COMPOSE_PROJECT_NAME=folio`. Leave `LANGFUSE_PUBLIC_KEY`/`LANGFUSE_SECRET_KEY` empty until step 7.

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

## 8. Data plumbing and ingest (fetch + CPU embed smoke of 500 books)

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
# 8.3 500-book run: required eval books first, then English top-N by downloads (resumable; 1 request/s to the mirror)
make ingest N=500 INGEST_ARGS="--eval-cache data/eval --downloads data/downloads.csv --root data/ingest --qdrant-url $Q --model-cache data/models/fastembed"
```

Pass: 8.1 dry run prints `questions=<number>` (not `?`) for both datasets; 8.2 prints `wrote 6000 rows` (a few fewer is fine);
8.3 ends with a JSON line `{"indexed": N, ..., "failed": 0}` and exit 0, and

```bash
dc exec postgres psql -U folio -d folio -c "select count(*), sum(n_chunks) from books where ingest_status='ingested'"
curl -s http://127.0.0.1:${QDRANT_PORT:-6333}/collections/chunks | grep -o '"points_count":[0-9]*'
```

show the same chunk total. Re-running 8.3 reports `unchanged`, not `indexed`. With `DATABASE_URL` set (compose) books, chapters and the cleaned
text go to Postgres (`books`, `chapters`, `book_texts`); without it they go to JSON files under `--root`.

## 9. Full corpus: GPU embedding (Kaggle/Colab) and snapshot restore

CPU embedding of about 1.4M chunks (5,000 books) is too slow; embed on a free GPU notebook and ship Qdrant snapshots back.
Notebook (T4, internet on), cells in order:

```bash
pip install -q qdrant-client==1.14.2 fastembed-gpu==0.6.1
git clone https://github.com/<owner>/folio.git && cd folio && git checkout <release-branch> && pip install -q -e .
curl -sL https://github.com/qdrant/qdrant/releases/download/v1.13.6/qdrant-x86_64-unknown-linux-gnu.tar.gz | tar xz && (./qdrant > /tmp/qdrant.log 2>&1 &)
# upload data/eval/*.jsonl and data/downloads.csv from the VM as a notebook dataset first
unset DATABASE_URL        # the notebook writes JSON files, not Postgres
python -m folio.ingest.cli --n 5000 --eval-cache data/eval --downloads data/downloads.csv --root /kaggle/working/ingest --qdrant-url http://localhost:6333 --gpu
python notebooks/synopsis_qwen.py      # Qwen2.5-3B-Instruct synopses -> synopses.jsonl (the file is `# %%` cells; paste them as notebook cells)
python -m folio.retrieval.routing /kaggle/working/ingest --synopses synopses.jsonl --eval-cache data/eval --qdrant-url http://localhost:6333
curl -s -X POST http://localhost:6333/collections/chunks/snapshots; curl -s -X POST http://localhost:6333/collections/books/snapshots
# download each snapshot with GET /collections/<name>/snapshots/<file> as chunks.snapshot and books.snapshot,
# plus /kaggle/working/ingest/{meta,text} and synopses.jsonl
```

`--gpu` makes the dense model use `CUDAExecutionProvider` (`FastEmbedEmbedder(providers=[...])`, needs `fastembed-gpu`; the BM25 sparse model stays on CPU).
If the `pip install` of `fastembed-gpu` and the repo's `fastembed` pin conflict in the notebook, uninstall `fastembed` first. Pass: the ingest log shows a CUDA provider, and `nvidia-smi` shows load while it runs.

On the VM:

```bash
mkdir -p snapshots && cp chunks.snapshot books.snapshot snapshots/        # file name = collection name
make snapshot-restore
vcp ingest data                                                           # puts meta/ and text/ under data/ingest/
wk python -m folio.ingest.repo_pg import-json data/ingest                 # JSON files -> Postgres books/chapters/book_texts
```

Pass: restore prints `restored 2 collection(s)`; `curl -s http://127.0.0.1:${QDRANT_PORT:-6333}/collections/chunks | grep -o '"points_count":[0-9]*'` is
non-zero (about 1.4M for 5,000 books) and `books` has one point per book; `import-json` prints `imported <N> books` (N = the notebook's book count);
`curl -s "http://localhost:${NGINX_PORT:-80}/api/books?limit=1"` shows `"total"` equal to N.

## 10. Books collection and synopses

Synopses come from the notebook (Qwen2.5-3B, never Claude). Leave out `--synopses` for the no-LLM fallback (title, author, subjects, opening text).
Step 9 already built `books` in the notebook; run this when you restored only `chunks`, changed synopses, or skipped the GPU path.

```bash
vcp synopses.jsonl data                                                   # skip for the no-LLM fallback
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
`FOLIO_RERANK_MODEL=minilm` unless the arm64 numbers say otherwise. Compose sets `FOLIO_RERANK_DIR=/app/data/models` for api and worker.

## 13. Eval runs

Reader: `claude -p`, `claude-haiku-5-5` (set by `make eval`), at most 200 questions per dataset per method, 4k budget only. Retrieval metrics
(routing@k, recall proxy@k) run on whole sets at 2k/4k/8k with no LLM. The real retrievers load on the first non-dry run; `--method` and `--dataset`
take a comma list or `all`.

```bash
make eval METHOD=all DATASET=all BUDGET=all EVAL_ARGS="--reader --reader-name claude --dry-run"
# 13.1 retrieval only, full sets, cheap rows first
make eval METHOD=bm25,dense,hybrid DATASET=all BUDGET=all
# 13.2 rerank rows cost ~3 s/query: sample them (hours otherwise)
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
