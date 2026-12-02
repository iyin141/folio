# go

PC work for plan 06 (API embeddings) is done. The VM agent may resume from runbook step 8.

embeddings: api

- Written: 2026-12-02T22:36:12Z (UTC)
- Branch: `folio/integration`, head `d53a161` (the commit before this file)
- Get the code: `git pull` in ~/folio, then rebuild the images (`langchain-openai` is a new dependency)
- Read first: `docs/plans/06_API_EMBEDDINGS.md`, then the changed steps in `docs/VM_RUNBOOK.md` (2, 8, 9, 10, 12) and `docs/VM_TAKEOVER.md`
- What changed: `FOLIO_EMBEDDINGS=api` (default; OpenAI `text-embedding-3-small` through LangChain), BM25 stays local, query vectors cached in `/app/data/emb_cache`, `emb_model` on every point (a mismatched collection fails loudly), `FOLIO_RERANK_MODEL=claude` (Haiku, eval capped at 200 questions), synopses from `python -m folio.retrieval.synopsis` (Haiku), Haiku-only guard in the runner, GPU notebook path removed
- Settled by default (plan 4.1): BM25 sparse stays local (no neural model, under 1 ms per chunk); hybrid search kept
- Checks at hand-off: Python suite passes with `FOLIO_EMBEDDINGS=fake` (no network in tests)
- Not done on the PC: the live smoke test (no `OPENAI_API_KEY` on the PC). Run it first on the VM: runbook 8.4 (smoke ingest), then `/api/ask` returns chunks and `/collections/chunks` shows size 1536
- Needs the user: `OPENAI_API_KEY` in the VM's `.env`, and a fresh Claude login on the VM (it expired)
