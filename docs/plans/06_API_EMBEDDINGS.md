# 06: Embeddings and reranking through LangChain on a hosted API

For the PC agent. Written 2026-12-02 by the VM agent, at the user's request. The VM work is paused until this lands.

## 1. Decision and reason

**The user's decision (2026-12-02):** embeddings must come from a hosted API, called through LangChain. Nothing heavy is computed on our machines.

The current code embeds locally with `fastembed` (bge-small ONNX on the CPU). The runbook's answer for scale was a Kaggle or Colab GPU notebook plus a Qdrant snapshot restore. The user rejected both:

- **The VM is shared and small.** It has 4 ARM cores and 24 GB of RAM, and the F1 app, the video pipeline, Firecrawl, Paperlens and other stacks also run on it. Local embedding of a 500-book corpus (about 200k chunks) takes hours of all four cores and slows every other app. Each new upload also embeds on the same box.
- **The GPU-notebook path needs the user's Kaggle or Colab account and manual notebook runs.** That is a hand step outside the pipeline, and the user does not want it.
- **LangChain is already the project's pipeline layer.** Plan 03 lists it for loaders, retrievers and the ask graph, and `langchain-core` is already pinned. An `Embeddings` object makes the provider a config value, not code.

## 2. What exists today (checked against `folio/integration` @ c18dab3)

| Place | Today | Uses compute |
|---|---|---|
| `folio/ingest/embed.py` | `Embedder` protocol (`dim`, `dense`, `dense_query`, `sparse`, `sparse_query`); `FastEmbedEmbedder` (bge-small, 384-d, plus fastembed BM25); `FakeEmbedder` | dense: yes |
| `folio/ingest/deps.py` `get_embedder()` | always `FastEmbedEmbedder` | |
| `folio/retrieval/factory.py` `_build()` | imports `FastEmbedEmbedder` directly | |
| `folio/retrieval/routing.py`, `folio/ingest/cli.py`, `folio/ingest/tasks.py`, `folio/uploads/tasks.py` | build or receive an embedder | |
| `folio/ingest/index.py` `ensure_collection(client, emb.dim)` | vector size already comes from `emb.dim` | |
| `folio/retrieval/rerank.py` | `Reranker` protocol; `OnnxCrossEncoder` (MiniLM, about 3 s/query on CPU; bge-reranker-v2-m3 80-100 s); `resolve_reranker(name, dir)` | yes |
| `notebooks/synopsis_qwen.py` | book synopses from Qwen2.5-3B on a GPU notebook | GPU |
| `folio/ingest/hf_fetch.py`, the `--gpu` flag, `FOLIO_MODEL_CACHE` | local model files | |

LangChain today is `langchain-core==1.8.5` plus `langgraph==1.2.24`, used only by the reader (`folio/reader/graph.py`, `folio/reader/claude_headless/adapter.py`).

## 3. Changes

1. **`LangChainEmbedder` in `folio/ingest/embed.py`.** It implements the same `Embedder` protocol around any `langchain_core.embeddings.Embeddings`:
   - `dense(texts)` calls `embed_documents` in batches. Batch size is config, default 128. It retries 429 and 5xx with backoff.
   - `dense_query(text)` calls `embed_query`.
   - `dim` is read from config, or measured once with one `embed_query("dim")`. Never hard-code 384.
   - `sparse` and `sparse_query` stay on fastembed BM25 (see 4.1).
2. **Provider factory, chosen by env.**
   - Env: `FOLIO_EMBEDDINGS=api|fastembed|fake`, default `api` once this lands. Then `EMBEDDINGS_PROVIDER` (for example `voyage`, `openai` or `cohere`), `EMBEDDINGS_MODEL`, and the provider's own key variable (`VOYAGE_API_KEY`, `OPENAI_API_KEY`, ...).
   - Import the provider's LangChain package lazily (`langchain-voyageai`, `langchain-openai`, `langchain-cohere`). Add the chosen one as a pinned dependency.
   - Use it in `get_embedder()`, in `retrieval/factory.py`, and everywhere `FastEmbedEmbedder(` is constructed (call sites listed in section 2).
3. **Embed each text once, never per run.** The API bills per token, so a re-embed costs money every time:
   - Ingest writes vectors to Qdrant, as today. Retrieval and evals read from Qdrant and embed only the query.
   - Add a small on-disk cache for query embeddings, keyed by (model, sha256(text)), under `/app/data/emb_cache`. Eval reruns over 10k NarrativeQA questions then cost nothing the second time.
   - Re-ingest must skip unchanged chunks. It already reports `unchanged`; keep that.
4. **Reranker behind the same switch.** Add an API reranker implementing `Reranker`, set with `FOLIO_RERANK_MODEL=api` and `RERANK_PROVIDER`/`RERANK_MODEL`. Use LangChain's document compressors (`VoyageAIRerank` in `langchain-voyageai`, `CohereRerank` in `langchain-cohere`). Keep `minilm` as an option; do not delete the ONNX path.
5. **Synopses (step 10) through the Claude headless adapter,** replacing the GPU notebook:
   - About 200 tokens per book, generated once and cached in `data/synopses.jsonl`.
   - Use the Claude headless adapter (Haiku). The user lifted the "never Claude" rule for synopses on 2026-12-02.
   - Keep the no-LLM fallback (title, author, subjects, opening text) as the `books_nollm` ablation (runbook 10.2).
6. **Config and docs.**
   - Add the new variables to `.env.example`, one per line, with the comment on its own line. Compose reads `KEY=   # text` as the value `# text`; see the commit `.env.example: S2_API_KEY comment...` in Paperlens.
   - In `docker-compose.yml`, pass the variables to `api` and `worker`.
   - Rewrite `docs/VM_RUNBOOK.md` step 9: remove the GPU notebook, the snapshot restore and `--gpu`. Update steps 10 and 12, and the model fetch notes in `docs/VM_TAKEOVER.md`.
   - Note the new data flow in plan 03 and the case study.
7. **Collections.** The API model's dimension differs from 384, so the `chunks` and `books` collections must be rebuilt. Nothing on the VM is ingested yet (section 6), so there is no migration to write. Store the model name in the collection metadata or the payload, so a mismatch fails loudly instead of returning garbage.

## 4. Points to settle with the user (do not guess)

1. **Keep BM25 sparse local?** The hybrid search needs Qdrant sparse vectors. fastembed BM25 is tokenising and stemming, with no neural model, and costs well under a millisecond per chunk. No embeddings API returns Qdrant-style BM25 vectors. Recommendation: keep it local and say so in the docs. "All on the API" otherwise means dropping hybrid search.
2. **Provider: decided by the user on 2026-12-02.**
   - Embeddings: **OpenAI** through `langchain-openai` (`OpenAIEmbeddings`, key `OPENAI_API_KEY`). Default model `text-embedding-3-small` (1536-d; `dimensions=` may shorten it). Set `EMBEDDINGS_PROVIDER=openai`. Build the factory so the provider stays an env value.
   - **LLM side: the existing Claude headless setup (user decision, 2026-12-02; this replaces the "grok" idea).** Any chat-model job goes through the reader's `claude -p` adapter (Folio `folio/reader/claude_headless/adapter.py`, the LangChain `RunnableLambda`; Paperlens the same headless reader in `packages/reader`). It runs on the user's subscription with `claude-haiku-5-5` (Haiku only, see below) and a JSON schema. No new LLM provider, key or package.
   - **Haiku only (user rule, 2026-12-02).** Every Claude call (reader, synopses, LLM rerank, anything added later) uses `claude-haiku-5-5`. Today the model can be overridden by env (`FOLIO_READER_MODEL`) and per call (`runner.py` line 162, `"--model", model or self.model`). Enforce it at that single point, which every caller goes through: before building `argv`, raise `ValueError` when the resolved model does not start with `claude-haiku`. Add a test that a Sonnet or Opus id is refused and that Haiku passes. Never fall back to another model on error or rate limit.
   - **Rerank:** OpenAI has no rerank API. Add an LLM reranker on the same Claude headless adapter (one call per query that scores the top-k candidates and returns the order as JSON), behind `*_RERANK_MODEL=claude`. Keep `minilm` working as the fallback. **Budget caveat:** every reranked query becomes one Claude call, so a full retrieval eval (10,557 NarrativeQA or 1,005 QASPER questions per method) spends subscription usage. The eval runner must apply the same per-run question cap as the reader (200), and all Claude work stops at 98% of the 5-hour window.
   - The user supplies the keys. Check the current price and free allowance before the full run.
3. **Synopsis model:** settled. The user chose the Claude headless setup (2026-12-02), which lifts the earlier "synopses never from Claude" rule. Generate them once with Haiku through the `claude -p` adapter, about 200 tokens per book, cached in `data/synopses.jsonl`, and stop at 98% of the usage window.

## 5. Cost size (estimate; measure on the first 20 books)

- Chunks are 400 tokens (`CHUNK_TOKENS`). Plan 03 estimates about 1.4M chunks for 5,000 books, so about 280 chunks per book.
- 500 top books plus the eval books (NarrativeQA test plus QuALITY dev, a few hundred more) come to about 750 books, 210k chunks and **about 85M tokens, embedded once.**
- Queries: 10,557 + 230 eval questions per method, cached after the first run, plus live `/ask` traffic. Negligible next to ingest.

## 6. VM state at the pause (so nothing is redone)

- Stack up at `~/folio` on 127.0.0.1:8180, `APP_UID=1001`. Migration `0003`, health, the session cookie and the backup all passed.
- `data/eval` holds `narrativeqa_test.jsonl` and `quality_dev.jsonl`. The dry run lists 10,557 and 230 questions.
- The Gutendex ranking (`data/downloads.csv`, `--n 1000`) is still running; Gutendex is overloaded. It uses no compute, and the result is reusable.
- **Not run:** model fetch, ingest, embeddings, routing, galaxy, rerank bench, evals. Nothing needs undoing.
- Blocked on the user regardless of this change: the VM's Claude login has expired, so `/ask` and the reader evals cannot run.

## 7. Done when

- `FOLIO_EMBEDDINGS=fake` keeps the whole test suite green, with no network in tests. New unit tests cover `LangChainEmbedder` with `langchain_core.embeddings.DeterministicFakeEmbedding`: batching, dim, retry on 429, and the query cache hit.
- One live smoke test on the PC with the user's key: 3 books ingested, `/api/ask` retrieval returns chunks, and the collection has the API dimension.
- Runbook and takeover guide updated. Commit on `folio/integration` and push.
- **Hand back:** rewrite `go.md` at the repo root with a new `Written:` time and the line `embeddings: api`. The VM agent polls for that line and resumes from runbook step 8.
