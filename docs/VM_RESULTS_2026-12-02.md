# Folio on the VM: results (2026-12-02 to 2026-12-06)

Written by the VM agent. Every runbook step with its Pass result, the numbers, what failed and why, and what still needs you.
The VM is the Oracle arm64 box (4 cores, 24 GB, shared). Folio listens on 127.0.0.1 only (nginx 8180, Qdrant 6340, Langfuse 3110);
reach it with an SSH tunnel (see `docs/DEMO.md`). Embeddings come from the OpenAI API through LangChain (`text-embedding-3-small`, 1,536-d);
BM25 stays local; every Claude call is `claude-haiku-5-5`.

## Runbook steps

| Step | Result | Pass |
|---|---|---|
| 0 Ports | 8180, 6340 and 3110 were free | yes |
| 1 Clone | `folio/integration` from GitHub | yes |
| 2 Env | `.env` with generated secrets, `APP_UID=1001`, OpenAI key, Claude login (host and containers) | yes |
| 3 Build and start | all 9 services healthy (Langfuse only after the healthcheck fix below) | yes |
| 4 Migrate | Alembic at `0003`; tables incl. `uploads`; Langfuse database present | yes |
| 5 Health | `/api/health` ok, metrics served, Claude CLI 2.1.305 in the worker, Celery `pong` | yes |
| 6 Backups | manual dump 34 KB, `pg_restore --list` prints a table of contents | yes |
| 7 Langfuse | `/api/public/health` ok; no account or project keys created (needs you) | partly |
| 8.1 Datasets | NarrativeQA 10,557 and QuALITY questions loaded; dry run printed numbers, not `?` | yes |
| 8.2 Ranking | `downloads.csv` has 1,000 rows (asked for 1,000, not 6,000; Gutendex answered 1 page in 20 and timed out or 503'd the rest, see below) | yes |
| 8.3/8.4 Smoke | the 263 books the evals need: indexed 263, failed 0, 48,100 chunks, vector size 1536 | yes |
| 8.5 500 books | indexed 499, unchanged 263, missing 1, failed 0. Postgres 762 books / 308,524 chunks; Qdrant exact count 308,524 (the collection summary's 309,906 is only an estimate) | yes |
| 9 Full corpus | no GPU notebook (decision 2026-12-02). 762 books instead of 5,000 | by decision |
| 10 Synopses | 762 Haiku synopses (742 + the 20-book check), then `books` 762 points | yes |
| 10.2 No-LLM ablation | `books_nollm` 762 points | yes |
| 11 Galaxy | 762 points (after the scikit-learn pin) | yes |
| 12 Rerankers | MiniLM fetched; median 11.95 s per query under load (about 6.6 s on a quiet box); bge-reranker-v2-m3 not fetched | yes |
| 13.1 Retrieval rows | 18 runs: bm25, dense, hybrid x 2k/4k/8k x two datasets, full sets (10,557 and 2,086 questions) | yes |
| 13.2 Rerank rows (1,000 questions) | skipped: 5 methods x 2 sets x 3 budgets at 7 to 12 s a query is more than 50 hours; covered by 13.3 | skipped |
| 13.3 Reader rows | 7 methods x 2 datasets x 200 questions at the 4k budget, Haiku. The re-ranked rows ran with `--no-deep-recall` (no recall@20/50) to halve the time | yes |
| 13.4 No-synopsis ablation | `two-stage-nollm`, 200 questions per set, no reader | yes |
| 14 Leaderboard | `data/leaderboard.md` and `.json` written; the web `/eval` leaderboard returns 200 in 1.8 s (after the fix below) | yes |
| RAPTOR | not run: no summary trees were built, so the method would equal two-stage | not run |

## Numbers (4k budget)

Retrieval columns for bm25, dense and hybrid use the full question sets; every other row and all reader columns use 200 questions per set,
so their intervals are wide. Recall is a proxy (a reference answer appears in the retrieved text).

| Method | Routing@1 | Routing@5 | Recall proxy @10 | NarrativeQA F1 | QuALITY accuracy |
|---|---|---|---|---|---|
| bm25 | 0.522 | 0.692 | 0.123 | 0.055 | 0.385 |
| dense | 0.436 | 0.656 | 0.124 | 0.051 | 0.240 |
| hybrid | 0.552 | 0.742 | 0.137 | 0.052 | 0.390 |
| hybrid-rerank | 0.495 | 0.713 | 0.115 | 0.052 | 0.420 |
| two-stage | 0.505 | 0.663 | 0.100 | 0.056 | 0.420 |
| two-stage-dos | 0.505 | 0.663 | 0.100 | 0.060 | 0.400 |
| oracle-book (given the right book) | 1.000 | 1.000 | 0.185 | 0.074 | 0.545 |
| two-stage-nollm (no synopses) | 0.416 | 0.604 | 0.100 | n/a | n/a |

What it says: hybrid search beats either half alone; book summaries help routing (two-stage 0.505 against 0.416 without them on NarrativeQA, 0.681 against 0.518 on QuALITY);
routing is not the main loss, because even the right book gives only 0.074 F1; most failures in the explorer are "right book, wrong passage".
Median latency under load: 4 to 5 s for the first-stage methods, 15 to 20 s with re-ranking and the reader. Equivalent cost about $1.7 per 1,000 questions (not billed; subscription).
Haiku usage: the 5-hour window peaked at 81% (the job stops itself at 90%); the weekly window reached 59%.

## What failed, and the fix

1. **Claude login unreadable in the containers.** The images ran as uid 1000, the VM user is 1001 and `.credentials.json` is mode 600. Fix: `APP_UID` build argument (default 1000) in the Dockerfile, compose and `.env.example`.
2. **Langfuse always "unhealthy".** Next.js bound to the container hostname, so the 127.0.0.1 healthcheck was refused. Fix: `HOSTNAME=0.0.0.0`.
3. **Gutendex ranking.** The public API answers an uncached page in minutes or returns 503; the job retried for over 2 hours. Fix: 180 s timeout, 10 retries, asked for the top 1,000.
4. **VM Firecrawl is broken.** Every scrape returns 502 `proxy-authentication-failed`, so book ingest used the Gutenberg mirror directly (`-e FIRECRAWL_BASE_URL=`) and link uploads cannot work. The Firecrawl stack is not ours; its proxy credentials need checking.
5. **Galaxy build crashed** (`check_array() got an unexpected keyword argument 'force_all_finite'`): `umap-learn` 0.5.7 against scikit-learn 1.9. Fix: pin `scikit-learn==1.7.2` in the galaxy extra, plus a test.
6. **`/api/eval/leaderboard` returned 502.** The endpoint loaded every question row of every run (10,557 rows) only to draw latency box plots, and uvicorn's 2-worker supervisor kills a worker that misses its fixed 5 s liveness ping. Fix: load only the first `MAX_SAMPLES` rows, once per run (test added), and run the API with one uvicorn worker.
7. **`/ask` failed until MiniLM was fetched.** The runbook fetches the reranker in step 12, after the first `/ask`; it must come before.
8. **OpenAI 429s.** The ingest got about one 429 in four requests; the client retries, so it only slowed (about 5 hours for 762 books).

## UI findings (not fixed)

- The Reader chapter text loses its paragraph breaks.
- Leaderboard: the no-synopsis method is drawn at F1 0 on the latency chart (its F1 is n/a); one NarrativeQA question shows garbled accents (an encoding problem in the dataset text); the recall curve is flat past 10 for runs made with `--no-deep-recall`; the table scrolls sideways at 1440 px.
- Galaxy: the subject legend lists several hundred entries.
- Ask: "Rerank 0 ms" in the trace; routing shows the model-load time on a cold start.

Update 2026-12-13 (branch `folio/vm-deploy-workflow`, not yet deployed): fixed the Reader paragraph breaks, the no-synopsis point at
F1 0 on the latency chart, the sideways scroll (the interval now sits under the mean), the Galaxy legend (top 12 subjects plus a
"Show all" button) and the trace times (the server now sends each stage's own time with the routing, retrieval and rerank events).
Left as they are: the garbled accents (dataset text) and the flat recall curve (runs made with `--no-deep-recall`).
The runbook gaps below are now folded into `docs/VM_RUNBOOK.md`.

## Needs you

1. **Going public** (nginx vhost, domain, firewall): not done by design. Say when.
2. **Langfuse account and keys**, if you want traces.
3. **Fix the VM Firecrawl proxy** (or tell me to point Folio at a different fetcher) to enable link uploads.
4. **Disk:** it reached 89% during the rebuilds and parsing and is now 77%. I cleared the Docker build cache once with your OK and will not prune again without asking.
5. **Revoke the Kaggle token** pasted in the chat when the work is finished.

## Runbook gaps (worth fixing in `docs/VM_RUNBOOK.md`)

- Fetch MiniLM before the first `/ask` (step 12 is too late).
- Step 2: `stat -c %u ~/.claude` is 1001 on this VM, not 1000: set `APP_UID`.
- Step 8: with `--eval-cache` the "smoke" ingest takes all 263 evaluation books, not 20; the dry run said 230 QuALITY questions but the runs use 2,086.
- Step 13.2/13.3 time: re-ranked runs cost 7 to 12 s a query here; plan 1 hour per 200 questions, or use `--no-deep-recall`.
- Disable Firecrawl for ingest explicitly (`-e FIRECRAWL_BASE_URL=`) while the VM Firecrawl is broken.
