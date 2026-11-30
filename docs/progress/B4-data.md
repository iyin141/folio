# B4 data: progress

**Phase 1: done.** Branch `folio/data`. Tests: `.venv/Scripts/python -m pytest` -> **124 passed, 1 skipped** (114 at my base + 10 new in `tests/integration/`; the skip is the real-Postgres test, set `TEST_DATABASE_URL`). No network, no models, no claude. No new dependencies (SQLAlchemy/Alembic already in pyproject, httpx already core).

## Commits
1. Postgres BookRepo and DbRunStore (migration 0002 book_texts), selected by DATABASE_URL
2. Eval CLI: real retrievers/readers wired lazily, comma lists, --dry-run; gutendex download counts; e2e smoke
3. VM runbook: ingest, GPU embedding and snapshot restore, books, galaxy, rerank, eval, leaderboard; JSON to Postgres import; make eval targets

## What was built
- **PgBookRepo** (`folio/ingest/repo_pg.py`) on `books` + `chapters` + new `book_texts(book_id, text, info)` (migration `0002`, model `BookText` appended to `folio/db/models.py`). Text lives in Postgres because the API container shares no data volume with the worker and `/books/{id}/passage` needs the exact text the offsets index into; ~0.3-1 MB per book, TOASTed, covered by the nightly pg_dump. `status` indexed/failed maps to `ingest_status` ingested/failed. `python -m folio.ingest.repo_pg import-json DIR` loads a JsonRepo dir (e.g. from the Kaggle run) into Postgres. `deps.make_repo(root)` / `get_repo`: `DATABASE_URL` set -> Postgres, else JsonRepo.
- **DbRunStore** (`folio/eval/store_pg.py`), no schema change: the string run id and summary fields live in `eval_runs.method_config` = `{"config", "run": {...}}`, QResult extras in `eval_results.gold/prediction/metrics`. Round trip is lossless (tested); re-saving an id replaces the run. `get_run` scans (id, method_config) rows (marked `ponytail:`; add an indexed `run_key` column past a few hundred runs). `default_store()`: DATABASE_URL -> DbRunStore, else JSON (`FOLIO_EVAL_DIR`).
- **Eval CLI**: `--method`/`--dataset` take a comma list or `all`; any method not in the fake registry triggers `wire_real()` (lazy: `build_retriever` + `register_methods`; `--retriever qdrant` uses B1's `register_with_eval` for bm25/dense/hybrid instead; default is B3b's one-class path so all 8 rows share one trim/budget implementation). `--reader-name claude|ollama` imports `folio.reader` only when needed. `book_id_for` = identity. Reader cap untouched (runner hard cap 200, 4k only). Store: DB when `DATABASE_URL`, `--results-dir` forces JSON. **`--dry-run`** prints runs (methods x datasets x budgets, question counts when the data file exists) and `expected reader calls`, loads nothing. Leaderboard CLI uses `default_store()` too.
- **Download counts**: pg_catalog.csv has none and gutenberg.org's top lists are HTML (not crawled). `python -m folio.ingest.gutenberg downloads --n 6000 --out data/downloads.csv` pages the Gutendex JSON API (`download_count`, most-downloaded first, English; 1 req/s, retries). It fetched fine from this PC (verified page 1 live; tests use a mock transport). Gutendex is community-run, not an official Gutenberg service; the `--downloads` file path stays the interface, so any other `id,downloads` source works.
- **Runbook** sections 8-14 filled (data plumbing + 500-book ingest, Kaggle/Colab GPU embedding + snapshot restore + JSON import, books/synopses, galaxy, rerank fetch/bench, eval, leaderboard). Flags checked against the code. `make eval METHOD=... DATASET=... BUDGET=... EVAL_ARGS=...` now works (the old target lacked the required `--dataset` and used a non-existent method name); `make ingest INGEST_ARGS`, `make leaderboard LB_ARGS`.
- **Tests** `tests/integration/`: repo + store on migrated SQLite (and Postgres when `TEST_DATABASE_URL`), env selection, JSON import, CLI dry run / wiring / DB store, Gutendex paging, and `test_e2e_smoke`: B1 fixture books -> ingest (FakeEmbedder, `QdrantClient(":memory:")`, PgBookRepo on SQLite) -> books index -> TwoStageRetriever -> eval runner (fake reader, oracle-book via identity) -> DbRunStore -> `/eval/runs`, `/books`, `/books/{id}/passage` via TestClient.

## Edits outside my listed paths (small, needed; revert if you disagree)
- `folio/db/models.py`: appended `BookText` (B0's `test_migration_matches_models` requires models = migrations).
- `folio/ingest/cli.py`, `folio/ingest/tasks.py`, `folio/retrieval/routing.py` (CLI main): `JsonRepo(...)` -> `make_repo(...)`, otherwise ingest/routing would ignore Postgres.
- `Makefile`: eval/ingest/leaderboard targets (vars above, `EVAL_ENV` sets `FOLIO_RERANK_DIR`, `FOLIO_MODEL_CACHE`, `FOLIO_READER_MODEL=claude-haiku-5-5`).
- `folio/eval/leaderboard.py`: default store = `default_store()`.

## DEFERRED-VM
All of docs/VM_RUNBOOK.md sections 8-14 (nothing there was run here): dataset downloads, Gutendex counts at scale, 500-book ingest into Postgres + Qdrant, Kaggle/Colab GPU run and snapshot restore, `import-json`, synopses, routing, galaxy, reranker fetch/bench, real `make eval` runs, leaderboard. Also the Postgres test: `TEST_DATABASE_URL=postgresql+psycopg://... pytest tests/integration/test_pg_repo_store.py` (it TRUNCATEs books and eval_runs, use a scratch DB).

## Open questions
- Leaderboard picks the newest run per (method, dataset, budget). A 200-question reader run therefore replaces the full-set 4k retrieval run (retrieval metrics then come from the 200 sample). Runbook runs reader runs last; B2 may want to merge retrieval-only and reader runs.
- No-LLM synopsis ablation is not scripted: `routing` CLI has no collection-name flag.
- `FastEmbedEmbedder` has no `providers=["CUDAExecutionProvider"]` argument, so the GPU notebook embeds on CPU until that one-liner is added (B1 file).
- Gutendex counts are last-30-day downloads; fine for ranking, not an official source.

## Needs from orchestrator
1. `folio/api/main.py`, after `app = create_app()`:
   `from folio.api.routers import eval as _eval; from folio.eval.store_pg import default_store; app.dependency_overrides[_eval.get_store] = default_store`
   (books already pick Postgres through `get_repo` when `DATABASE_URL` is set; compose sets it for api and worker).
2. Compose (B5): `api` and `worker` need one shared volume at `/app/data` (galaxy file, models, RAPTOR trees), and the api needs `FOLIO_RERANK_DIR`, `FOLIO_RERANK_MODEL`, `FOLIO_MODEL_CACHE`, `FOLIO_GALAXY_FILE` (the `x-app-env` block passes only DATABASE_URL, REDIS_URL, QDRANT_URL, OLLAMA_URL, LANGFUSE_*).
3. Dockerfile: install the optional groups (`pip install ".[ingest,eval,galaxy]"`) so `EXTRA_PIP` can stay empty; the pins are already in pyproject.
4. `/eval/leaderboard` endpoint for the UI (U1 asked): `folio.eval.leaderboard.build_leaderboard(default_store().list_runs(), budget)` is the body.
