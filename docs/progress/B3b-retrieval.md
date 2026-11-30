# B3b retrieval: progress

**Phase 1: done** (books routing, two-stage retriever for all 8 plan rows, reranker + latency measurement, RAPTOR build/search/cost estimator, `/galaxy`, factory). Branch `folio/retrieval`.
Tests: `.venv/Scripts/python -m pytest` -> **all green, 113 tests** (96 from the other branches at my base + **17 new** in `tests/retrieval/`), no network, no models, no claude calls. `ruff check` clean on my files.

## Files
`folio/retrieval/`: `routing.py` (books collection, synopsis sources, `BookRouter`, `python -m folio.retrieval.routing`), `pipeline.py` (`TwoStageRetriever`, `trim_to_budget`, `register_methods`), `rerank.py` (interface, `FakeReranker`, `OnnxCrossEncoder`, fetch + bench CLI), `raptor.py`, `galaxy_build.py`, `factory.py`, `NEEDS.md`.
`folio/api/routers/galaxy.py`, `notebooks/synopsis_qwen.py` (DEFERRED-VM outline), `tests/retrieval/`.

## Design decisions worth knowing
- **One class, every row is a MethodConfig.** `register_methods(retriever)` registers all 8 names in `folio.eval.registry.METHODS` (RAPTOR included now). It does NOT touch B1/B2/B3a code; I wrote my own passage search (MatchAny filter, rerank before the trim) because `QdrantRetriever` takes one `book_id` and trims internally.
- **Stage 1 routing** = RRF over (hybrid dense+sparse search of `books`) and (a vote: per-book sum of 1/(60+rank) over the top-50 passage hits). `BookHit.score` is that fused score. Passage-only methods still return `routed_books` (top 5 by vote alone) so routing@1/@5 exist for every row.
- **Books vectors:** dense from the synopsis, sparse from title + author + synopsis, point id = `Book.id`, payload = Book fields + `synopsis` + `is_benchmark`. Synopsis = JSONL file (`{"id","synopsis"}`) if it has the id, else title + author + subjects + first 200 tokens (no-LLM fallback).
- **Budgets (equal for all methods):** one `trim_to_budget` applied to the final ranked list (top hit always kept, stop at the first overflow; same rule as B1). **DOS reorders after the trim** (trim picks by relevance, then the surviving set is sorted by (book, start_char)); the reverse would cut the end of the book. Depth = `max(top_k, budget // 100)` passages, so 2k/4k/8k really differ (with `top_k=10` and ~400-token chunks, 4k and 8k would be identical otherwise). This changes `top_k` from "exact count" to "minimum depth"; flagging for the orchestrator.
- **Timings:** `timings_ms` keys are disjoint stages (`embed_query`, `route`, `passages`, `raptor`, `rerank`, `trim`), no `total`, because `eval.runner` sums the values.
- **Oracle:** `oracle_book` needs the gold id as `book_id`; without one (movie rows) it degrades to an unfiltered search instead of crashing the run.
- **RAPTOR clustering is numpy k-means (k-means++), not UMAP+GMM** (documented in `raptor.py`; no sklearn/umap dependency). Summary nodes become `Hit`s with `chapter_idx = -level`, `chunk_idx = 1_000_000 + node idx`; collapsed tree = RRF of leaf hits and cosine-ranked summary nodes of the routed books. No tree for a book = leaves only.
- **Reranker runs as ONNX (int8) through onnxruntime + tokenizers**, both already installed with fastembed: no torch / sentence-transformers needed. Config value `FOLIO_RERANK_MODEL` = `minilm` (default) | `bge-m3` | `fake` | a model dir.
- `/galaxy` returns `[]` when `data/galaxy.json` (env `FOLIO_GALAXY_FILE`) is missing. `galaxy_build --reducer umap|pca`; tests use pca.

## Reranker latency (this PC: Windows 11, 12 logical cores, onnxruntime CPU, int8, batch 16, max 512 tokens, 50 candidates of ~400 tokens)
| Model | Result | Status |
|---|---|---|
| MiniLM cross-encoder (`Xenova/ms-marco-MiniLM-L-6-v2`, int8 ONNX, 23 MB) | **2.88 s/query median** (runs 2.96 / 2.77 / 2.88), load 0.76 s | MEASURED. Sanity: relevant pair scored +7.2, irrelevant -11.3 |
| `bge-reranker-v2-m3` (int8 ONNX, ~570 MB) | **not measured here**; estimate 80-100 s/query | DEFERRED-VM. The download ran at ~10-25 KB/s on this network (MiniLM's 23 MB took 13 min), so 570 MB was not feasible. Estimate = F1's measured ~80 s/query and ~28x MiniLM's encoder compute (24 layers x 1024-d vs 6 x 384-d) |

Earlier proxy run with the same-architecture bi-encoder `all-MiniLM-L6-v2` int8 gave 3.4-3.7 s (passages of 512 tokens), consistent.
**Decision: default `FOLIO_RERANK_MODEL=minilm`.** bge-reranker-v2-m3 at ~1.5 min/query is not acceptable for the app or an eval sweep on CPU; it stays a one-line config switch (`bge-m3`) to test on the VM. MiniLM at ~3 s is slow for a chat app too: if it hurts, lower `rerank_pool` (50 -> 20-30; cost is ~linear in candidates).

## DEFERRED-VM
```
# 0. models (VM has normal bandwidth; this PC measured ~10-25 KB/s from huggingface)
python -m folio.retrieval.rerank fetch minilm  models/ && python -m folio.retrieval.rerank fetch bge-m3 models/
python -m folio.retrieval.rerank bench models/ minilm bge-m3          # arm64 numbers; decide FOLIO_RERANK_MODEL
# 1. synopses: notebooks/synopsis_qwen.py on Kaggle/Colab GPU (Qwen2.5-3B-Instruct) -> synopses.jsonl
# 2. books collection (after the chunks index exists)
python -m folio.retrieval.routing data/ingest --synopses synopses.jsonl --benchmark-ids benchmark_gutenberg_ids.txt [--qdrant-url $QDRANT_URL]
python -m folio.retrieval.routing data/ingest --benchmark-ids benchmark_gutenberg_ids.txt     # ablation: no-LLM synopses (use a second Qdrant path or collection)
# 3. galaxy
uv pip install umap-learn==0.5.7 && python -m folio.retrieval.galaxy_build --out data/galaxy.json --ingest-dir data/ingest
# 4. RAPTOR: estimate first (no calls), then a capped build on the eval books only
python -c "from folio.retrieval.raptor import estimate_cost; print(estimate_cost([N_CHUNKS_PER_BOOK...]))"
#   build per book: build_book_tree(client, emb, JsonTreeStore('data/raptor'), ClaudeSummarizer(max_calls=CAP), book_id)
#   serve with FOLIO_RAPTOR_DIR=data/raptor
```

## Open questions
- Is changing `top_k` to a minimum depth (budget-driven) acceptable, or should every row keep exactly 10 passages and only 2k trim bind? (At ~400 tokens/chunk, top_k=10 fills 4k, so 8k would equal 4k.)
- `folio/ingest/search.QdrantRetriever.retrieve` puts `total` plus the legs in `timings_ms`; `eval.runner` sums all values (double counts). B1/B2 fix; my retriever avoids it.
- Retrieval over the full 10k NarrativeQA questions with rerank at ~3.6 s/query (MiniLM, this PC) is hours per method; reduce `rerank_pool` (50 -> 30) or run retrieval-metric sweeps with rerank rows on a sample if the VM is slower.

## Needs from orchestrator
- Deps: `folio/retrieval/NEEDS.md` (only `umap-learn==0.5.7` is new; onnxruntime/tokenizers/numpy come with fastembed). Add an optional group `retrieval`.
- Integration wiring: `folio.api.routers.ask.RETRIEVER_FACTORY = folio.retrieval.factory.build_retriever`; call `folio.retrieval.pipeline.register_methods(build_retriever())` where B2's CLI/registry is set up (the factories ignore the questions).
- Oracle needs the Gutenberg id -> `Book.id` map; as `Book.id` IS the Gutenberg id, `book_id_for = lambda g: g` works (B2's open question).
- Decide where `FOLIO_RERANK_DIR` (models) and `FOLIO_RAPTOR_DIR` live in compose.
