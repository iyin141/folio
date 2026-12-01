# Folio: start here

Folio does library-scale book question answering. It routes to the right book among about 5,000 Project Gutenberg books, then retrieves passages, then answers, and it publishes a leaderboard of retrieval methods measured on NarrativeQA and QuALITY.

## Read, in order

1. `../HANDOFF.md`: workflow, usage cap, PC vs VM, the problems already solved.
2. `../shared/00_RESOURCES_AND_SKILLS.md`: libraries, datasets, infra facts.
3. `03_FOLIO_BOOKS_RAG_BACKEND.md`: the backend build prompt, phases 1-5.
4. `04_FOLIO_BOOKS_RAG_UI.md`: the UI build prompt.

## Status

Not started; no repo exists yet. Create a new repo (for example `C:/Users/iyino/Videos/folio`) and ask the user for the GitHub repo name before the first push.

## Overrides to the prompt files (user decisions)

- **Reader LLM:** Claude headless (`claude -p`) on the subscription, not an API key and not Ollama by default. Reuse the F1 runner design (`F1-project/wt/integration/backend/api/assistant/llm.py`). Ollama remains an optional cheap-sweep profile.
- **Large work runs on the VM** (or a Kaggle/Colab GPU, then a snapshot restore on the VM): the Gutenberg corpus, embedding 500-5,000 books, dataset downloads, and real eval sweeps. The PC builds code, tests with small fixtures, and runs at most a 20-50 book smoke corpus.
- **Stack runs inside compose**, including Postgres. arm64 images. One `VM_RUNBOOK.md`.

## Suggested agent split (adapt after reading the prompts)

| Agent | Branch | Scope |
|---|---|---|
| B0 infra | `folio/infra` | repo skeleton, FastAPI app, compose (api, worker, qdrant, postgres, redis, langfuse, nginx), CI, Makefile |
| B1 ingest | `folio/ingest` | Gutenberg ingestion, chapters, chunking, Qdrant dense and sparse indexes, `/search` |
| B2 eval | `folio/eval` | NarrativeQA and QuALITY loaders, metrics, bootstrap CIs, leaderboard, Langfuse datasets |
| B3 retrieval | `folio/retrieval` | two-stage routing, reranker, DOS ordering, RAPTOR ablation, `/ask` SSE |
| U1 UI | `folio/ui` | Ask, Reader, Galaxy, Leaderboard, About (prompt 04), starting against mocks |

**Order:**
1. B0 plus B2 first, so the eval exists before the system.
2. Then B1, then B3.
3. U1 once the API contract is stable.

## Lessons from F1 that apply directly

- **Reranker:** measure CPU latency before choosing one.
- **Metadata filters:** a year/metadata filter beat the reranker in F1. Here the equivalent is book routing.
- **Evidence numbering:** number evidence ids with a counter, and test with fakes that return several hits per call.
- **Eval cost:** cap live e2e eval calls (about 60 per run) and report the USD cost.
