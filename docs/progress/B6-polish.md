# B6 polish: progress

**Phase 1: done.** Branch `folio/polish`. Tests: `.venv/Scripts/python -m pytest` -> **135 passed, 1 skipped** (baseline 129 + 1; +6 new). `docker compose --env-file .env.example config -q` passes. No Docker started, no network, no claude.

## Commits
1. Runner records per-question timings, evidence spans and recall_proxy@1..50
2. Leaderboard merges retrieval-only and reader runs
3. Books payload carries benchmark kind; galaxy `b` 0/1/2; routing CLI `--eval-cache`, `--collection`
4. FastEmbedEmbedder `providers`, ingest `--gpu`
5. No-LLM ablation method `two-stage-nollm`
6. Compose shared volume + FOLIO_* env, Dockerfile extras
7. Runbook edits (+ this file and `docs/README_DRAFT.md` in the last commit)

## What changed
1. **Runner**: `QResult` gains `timings_ms` (retriever stages + `reader`), `evidence` (`[{book_id,start_char,end_char}]` of the hits handed to the reader) and `recall_at` (k -> bool). Run metrics `recall_proxy@k` for k = 1,3,5,10,20,50 (`recall_proxy@10` now comes from the deep list too; `QResult.recall`, used for failure labels, still means "in the budget-trimmed hits"). `DbRunStore` persists the three new fields inside `eval_results.metrics` (no migration). **No contract change**: for the recall metric the runner makes a second `retrieve()` with the same MethodConfig, `top_k=50`, `dos_order=False` and a budget key `"recall"` (set with `model_copy`, which skips validation). `TwoStageRetriever` and `QdrantRetriever` now treat a budget key not in `BUDGET_TOKENS` as "no trim" (depth = `top_k`). **Cost: one extra retrieval per question, about 2x retrieval time; rerank rows rerank their 50-candidate pool twice.** `--no-deep-recall` (CLI) / `deep_recall=False` skips it (curve then stops near @10). The deep call's time is not added to `latency_ms`. Reader cap and E1..En counter untouched. Hand-checked tests: answer at rank 7 -> recall 0,0,0,1,1,1; call args; spans; timings keys.
2. **Leaderboard**: per (method, dataset, budget) the newest reader run (`n_reader > 0`) and newest retrieval-only run are merged: routing and recall from the retrieval run (full set), F1/ROUGE-L/METEOR/accuracy/cost/p50 latency from the reader run (latency falls back to the retrieval run), curve from the retrieval run, `stages.reader` from the reader run. Row adds `reader_runs` and `n` (`{dataset: {retrieval, reader}}`); markdown adds a column "n (retrieval / reader)"; each CI cell still carries its own n; latency cells now carry n. Snapshot regenerated; merge test added.
3. **Benchmark kind**: books payload `benchmark` = narrativeqa | quality | none (plus the old `is_benchmark`). `folio.ingest.gutenberg.benchmark_kinds_from_eval_cache`; `routing --eval-cache DIR` sets it; an id only in the legacy `--benchmark-ids` file counts as narrativeqa; a book in both datasets = narrativeqa. `/galaxy` `b` = 0/1/2 (older payloads with only `is_benchmark` = 1).
4. **GPU**: `FastEmbedEmbedder(providers=["CUDAExecutionProvider"])` (dense model only; BM25 is CPU), `ingest --gpu`. Runbook step 9 uses it.
5. **Ablation**: `routing --collection books_nollm` (no `--synopses`), `registry.ABLATIONS["two-stage-nollm"]` (not in `--method all`), `register_methods` wires it to a retriever routing on `books_nollm` (`TwoStageRetriever.with_books`). Leaderboard row name `two-stage-nollm`, sorted after the 8 plan rows. Runbook 10.2 and 13.4.
6. **Compose**: `app_data` volume at `/app/data` for api and worker; `x-app-env` passes FOLIO_INGEST_DIR, FOLIO_MODEL_CACHE (`/app/data/models/fastembed`), FOLIO_RERANK_DIR (`/app/data/models`), FOLIO_RERANK_MODEL, FOLIO_RAPTOR_DIR, FOLIO_GALAXY_FILE, FOLIO_READER_MODEL, HF_HUB_OFFLINE. Dockerfile installs `.[ingest,eval,galaxy]`, creates `/app/data` owned by uid 1000 (a named volume inherits it). `EXTRA_PIP` stays, normally empty. Makefile `EVAL_ENV` now empty (compose carries the values). `--profile web` removed from the runbook.
7. **README**: `docs/README_DRAFT.md` (orchestrator moves it to `README.md`).
8. **Consistency pass**: every FOLIO_*/env var, `make` target and CLI flag in `docs/VM_RUNBOOK.md` checked against code and `--help`; fixed: `worker_data` -> `app_data` in `vcp`, the EXTRA_PIP/shared-volume paragraph, benchmark-ids step, the "newest run replaces" comment, the missing-flag open questions, web service in the healthy list.

## DEFERRED-VM
- New runbook commands, never run: `ingest --gpu` on a CUDA notebook (fastembed-gpu vs fastembed pin conflict possible, see runbook), `routing --eval-cache ... --collection books_nollm`, `make eval METHOD=two-stage-nollm`, compose with the shared volume (arm64 build, volume ownership), and the real size of the deep recall pass (about 2x retrieval time, rerank rows included).
- Existing Postgres rows from earlier runs lack the new QResult fields (they load with defaults); re-run to fill the UI.

## Open questions
- Deep recall doubles rerank cost on rerank rows. If the VM is too slow, run those rows with `--no-deep-recall` and accept a curve that stops near @10, or lower `rerank_pool`.
- The `README_DRAFT.md` licence lines (NarrativeQA, QuALITY, models) are from memory and flagged as unverified in the text.
- Folio's own code licence is not decided.

## Needs from orchestrator
1. Move `docs/README_DRAFT.md` to `README.md` (the Dockerfile copies `README.md` into the build stage; keep that file present). Fill the TBD cells after the VM run from `make leaderboard`.
2. Still open from earlier phases and not touched (orchestrator-only files): `folio/api/main.py` override `app.dependency_overrides[_eval.get_store] = default_store`; `folio/api/app.py` including `passages` is already present at this base; `pyproject.toml` extras are already there. Optional: a `fastembed-gpu` extra for the notebook.
3. Web: `web/lib/types.ts` leaderboard row type could add optional `reader_runs` and `n` (UI ignores unknown fields today).
