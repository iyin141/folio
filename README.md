# Folio

Folio answers questions over a library of Project Gutenberg books (762 on the VM today, 5,000 planned) and measures how well each retrieval method finds the
right book, the right passage and the right answer. The code is a FastAPI backend, a Qdrant index, a Next.js UI and an eval harness that
produces the leaderboard below with one command.

## The research gap

NarrativeQA and QuALITY, the usual long-document QA benchmarks, hand the system the one document a question is about and ask it to
retrieve inside it. A real library does not work that way: you have to find the book first. As far as I could find, no published benchmark
measures retrieval across a whole library. Folio mixes every Gutenberg book that NarrativeQA and QuALITY reference into about 5,000
other books, so each question has thousands of distractor books, and compares retrieval methods at equal token budgets.

Headline numbers (VM run, 762 books, 4k budget):

- Book routing@5: **0.742** (hybrid), **0.663** (two-stage)
- Answer F1 (NarrativeQA), two-stage + DOS vs the oracle-book upper bound: **0.060** vs **0.074**

## Leaderboard

4k token budget. Cells are means; the `/eval` page and `data/leaderboard.md` add 95% bootstrap CIs. Passage recall is a proxy: a reference answer appears in the retrieved text after
normalisation. NarrativeQA has no gold passages. METEOR is exact-match only (no stems or synonyms), so it reads slightly below the
official script. Cost is the Claude CLI's `total_cost_usd`, an equivalent cost; the subscription is not billed per call. Retrieval columns
come from full-set runs with no LLM; answer columns from a 200-question sample per dataset per method (the reader cost cap).

| Method | Book routing @1 | Book routing @5 | Recall proxy @10 | NarrativeQA F1 | QuALITY acc. |
|---|---|---|---|---|---|
| BM25 (passages only) | 0.522 | 0.692 | 0.123 | 0.055 | 0.385 |
| Dense | 0.436 | 0.656 | 0.124 | 0.051 | 0.240 |
| Hybrid (BM25 + dense, RRF) | 0.552 | 0.742 | 0.137 | 0.052 | 0.390 |
| Hybrid + cross-encoder rerank | 0.495 | 0.713 | 0.115 | 0.052 | 0.420 |
| Two-stage: book routing, then hybrid + rerank | 0.505 | 0.663 | 0.100 | 0.056 | 0.420 |
| Two-stage + DOS ordering | 0.505 | 0.663 | 0.100 | 0.060 | 0.400 |
| RAPTOR (collapsed tree) on routed books | not run | not run | not run | not run | not run |
| Oracle book (upper bound) | 1.000 | 1.000 | 0.185 | 0.074 | 0.545 |
| Ablation: two-stage, routing on no-LLM synopses (`two-stage-nollm`) | 0.416 | 0.604 | 0.100 | n/a | n/a |

These are the VM run of 2026-12-02 to 12-06 over 762 books (the 263 books the evals reference plus 499 others), not the planned 5,000;
the full corpus needs a GPU notebook and was left out by decision. Retrieval columns for BM25, dense and hybrid use the full question
sets; every other row and all reader columns use 200 questions per set, so their intervals are wide. The full table with confidence
intervals, ROUGE-L, METEOR, p50 latency and cost is `data/leaderboard.md` on the VM and the `/eval` page. Median latency under load was
4 to 5 s for the first-stage methods and 15 to 20 s with re-ranking and the reader; the equivalent cost was about $1.7 per 1,000 questions.
Details: [docs/VM_RESULTS_2026-12-02.md](docs/VM_RESULTS_2026-12-02.md).

What it says: hybrid search beats either half alone; book summaries help routing (0.505 against 0.416 without them on NarrativeQA);
routing is not the main loss, because even the right book gives only 0.074 F1, and most failures are "right book, wrong passage".

Regenerate: `make leaderboard LB_ARGS="--budget 4k --md data/leaderboard.md --json data/leaderboard.json"`. The `/eval` page of the UI
shows the same data plus per-stage latency, the recall curve (@1 to @50) and a failure gallery (wrong book, right book wrong passage,
reader error). If a simple method wins, the table says so.

## How it works

1. **Ingest.** Gutenberg text is downloaded from the official mirror (ranged requests, resumable), the licence header and footer are
   stripped, chapters are detected, and each chapter is cut into 400-token chunks with 50 overlap. Every chunk keeps exact character
   offsets into the cleaned book text. Chunks go into Qdrant with a dense bge-small vector and a sparse BM25 vector.
2. **Route.** Each book has one vector built from a short synopsis (written by a small local model on a GPU notebook, never by Claude).
   A question is matched against the `books` collection and against a vote from the top passage hits; the top B books are kept.
3. **Retrieve.** Hybrid search (dense + BM25, reciprocal rank fusion) filtered to those books, then an ONNX cross-encoder rerank, then a
   trim to the token budget (2k, 4k or 8k, the same rule for every method). DOS ordering re-sorts the surviving passages into reading order.
4. **Read.** The passages are numbered E1..En in prompt order and sent to Claude (`claude -p` headless, `claude-haiku-5-5`), which
   returns JSON: answer, `evidence_ids`, confidence. The UI turns the ids into links back to the exact passage in the book.
5. **Measure.** The eval runner repeats steps 2 to 4 for every question of a method, scores them, and stores the run.

Every retrieval method is a `MethodConfig` (flags for sparse, dense, fusion, rerank, two-stage, DOS, RAPTOR, oracle), not a code fork.

## Architecture

Drawn from the modules in this repo (the Archify skill was not available when this was written, so it is hand-made Mermaid).

```mermaid
flowchart LR
  user([Browser]) --> nginx
  claude_mcp([MCP client]) -.-> mcp[folio.mcp_server<br/>search_library, route_books, get_passage]

  subgraph compose[docker compose]
    nginx --> web[web<br/>Next.js UI]
    nginx -->|/api| api

    subgraph api[api: FastAPI folio.api]
      routers[routers: health, books, search,<br/>ask SSE, eval, galaxy, passages]
    end

    routers --> graph[folio.reader.graph<br/>LangGraph: retrieve, evidence, answer]
    graph --> retr[folio.retrieval.pipeline<br/>TwoStageRetriever]
    routers --> retr
    retr --> route[routing.BookRouter]
    retr --> rerank[rerank.OnnxCrossEncoder<br/>minilm or bge-m3]
    retr --> raptor[raptor.py<br/>collapsed tree]
    graph --> reader[folio.reader.claude_reader]
    reader --> cli[[claude -p headless<br/>claude_headless.runner]]

    route --> qdrant[(Qdrant<br/>chunks, books, books_nollm)]
    retr --> qdrant
    routers --> pg[(Postgres<br/>books, chapters, book_texts,<br/>eval_runs, eval_results)]

    worker[worker: Celery<br/>folio.ingest.tasks, folio.eval] --> redis[(Redis)]
    api -.-> redis
    worker --> ing[folio.ingest<br/>gutenberg, text, embed, index]
    ing --> qdrant
    ing --> pg
    worker --> ev[folio.eval<br/>runner, metrics, leaderboard]
    ev --> retr
    ev --> reader
    ev --> pg

    langfuse[Langfuse v2] -.- worker
    langfuse -.- api
    langfuse --> pg
  end

  gpu([Kaggle / Colab GPU<br/>embeddings, synopses]) -. Qdrant snapshot .-> qdrant
  shared[(app_data volume<br/>/app/data: galaxy.json, models, raptor)] --- api
  shared --- worker
```

`folio/contracts.py` holds the shared types (`Book`, `Chunk`, `Hit`, `MethodConfig`, `Retriever`, `Reader`, the `/ask` events). The UI's
TypeScript types are checked against them in `tests/api/test_contract.py`.

## Run it

**Local, mock UI (no backend, nothing to install but Node):**

```bash
cd web && pnpm install
NEXT_PUBLIC_MOCK=1 pnpm dev          # http://localhost:3040, synthetic data, "mock data" badge in the header
```

**Local tests:**

```bash
uv venv .venv && uv pip install --python .venv -e ".[ingest]" pytest==8.3.5
.venv/bin/python -m pytest           # Windows: .venv/Scripts/python
```

The tests use fakes and an in-memory Qdrant. They never touch the network, Claude or a model download.

**Docker Compose (api, worker, web, Qdrant, Postgres, Redis, Langfuse, nginx):**

```bash
cp .env.example .env                 # set POSTGRES_PASSWORD, DATABASE_URL, Langfuse secrets, CLAUDE_HOST_DIR
docker compose up -d --build
make migrate
curl -s localhost/api/health
```

The reader needs a logged-in Claude Code session on the host (`~/.claude`, mounted into the worker). There is no API key anywhere.

**The full system (500 to 5,000 books, real eval runs):** follow [docs/VM_RUNBOOK.md](docs/VM_RUNBOOK.md) step by step. It covers the
GPU embedding run on Kaggle or Colab, Qdrant snapshot restore, synopses, the galaxy, rerankers, `make eval` and the leaderboard. Each
step has a pass condition. `make eval METHOD=all DATASET=all BUDGET=4k EVAL_ARGS="--reader --reader-name claude --limit 200"` is the
reader run (about 3,200 Claude calls).

## What came from the existing Claude headless pipeline, and what changed

Plan 03 required reusing the Claude headless integration from earlier work instead of building a new reader. The generic parts were read
and re-implemented here in `folio/reader/claude_headless/`; nothing domain-specific from those projects was copied (this repo is public).

Kept from the earlier pipeline:
- Calling the `claude` CLI as a subprocess on the logged-in subscription, prompt on stdin, JSON on stdout, no API key.
- The error classes and retry policy: rate limit (backoff), expired login (never retried), bad JSON (once), timeout (once).
- A fake runner so tests never start a process.
- Resolving the real `claude.exe` behind the npm shim on Windows.

Changed for Folio:
- Input is the numbered evidence list (E1..En by a counter in prompt order), and output is the structured answer JSON
  (`answer`, `type`, `evidence_ids`, `confidence`, plus `choice` for QuALITY multiple choice) enforced with `--json-schema`.
- One streaming call gives both live tokens and the structured answer: with a schema the model answers through a StructuredOutput tool
  call, so the runner decodes the growing `answer` string from the partial JSON deltas.
- The call runs with no tools, an empty temporary working directory, `--no-session-persistence`, `--disable-slash-commands` and
  `--safe-mode`, and never `--bare` (which ignores the subscription login).
- The reader sits behind a small `Reader` interface. An Ollama reader exists as an ablation. A Claude API reader was not built.
- Cost is recorded as the CLI's `total_cost_usd` and labelled "equivalent cost".

## What didn't work (so far)

From the build and smoke runs; none of this is hidden from the results.

- **bge-reranker-v2-m3 on CPU is too slow.** About 570 MB as int8 ONNX, estimated at 80 to 100 seconds per query on CPU from an earlier
  project's measurement (not measured here: the model download ran at 10 to 25 KB/s). The default is the MiniLM cross-encoder
  at 2.9 s per query on a 12-thread PC, which is still slow for chat; rerank rows are sampled instead of run on all 10k questions.
- **Gutenberg mirrors failed repeatedly.** `aleph.gutenberg.org` served a mismatched TLS certificate, `www.gutenberg.org` returned 503 to
  scripted clients, and the official `pglaf.org` mirror stalled mid-run, so the smoke ingest indexed 3 real books instead of 20 to 50.
  The 15 MB `pg_catalog.csv` never finished downloading there, so those books carry stub titles. Downloads are now ranged, resumable and
  rate-limited. No gutenberg.org pages are crawled.
- **No download counts in the Gutenberg catalog.** Popularity ranking uses the Gutendex community API (last-30-day downloads), which is
  not an official Gutenberg service. Without it the ranking falls back to ascending id.
- **METEOR is exact-match only.** No NLTK, WordNet or stemming, so it is labelled "METEOR (exact)" and reads slightly below the official
  number. ROUGE-L uses NarrativeQA's own formulation (LCS F-score, beta 1.2).
- **Recall proxy, not recall.** NarrativeQA has no gold passages, so recall is "a reference answer appears in the retrieved text". It
  over-counts short common answers and under-counts paraphrases. recall@20 and @50 needed a second, untrimmed retrieval per question,
  because the token budget cuts final hits to about 10 passages.
- **QuALITY only partly maps to the library.** 1,552 of 2,086 dev questions point to a Gutenberg book; the Slate and misc articles
  (534 questions) are excluded from routing.
- **RAPTOR uses k-means, not UMAP + GMM.** To avoid a scikit-learn and UMAP dependency in the serving path. It is a weaker replica of the
  paper's tree, and the leaderboard row is for that variant.
- **Mixed latency numbers.** Qdrant latency from the smoke run came from local brute-force mode over 347 chunks and says nothing about
  1.4M chunks; it has to be re-measured on the VM.
- **Network flakiness on the build PC.** Large Hugging Face downloads died with SSL record errors (512 KiB ranged chunks work), and npm
  installs took tens of minutes. The Astryx UI component library was dropped for that reason.
- **Docker builds were not run on the build PC** (Docker Desktop off for parts of the build): the arm64 images, the worker's CLI install and
  the whole compose stack are checked on the VM first.

## Licences and data

- **Project Gutenberg texts** are public domain in the US; the Gutenberg licence header and footer are stripped before indexing, and
  the "Project Gutenberg" name has its own trademark terms. Downloads use the official mirror and offline catalog, no page crawling.
- **NarrativeQA** (Kocisky et al., 2018): the question-answer annotations are distributed under the licence on the dataset's repository
  and Hugging Face card (Apache 2.0 at time of writing). Its stories come from Gutenberg; its movie scripts are not Gutenberg and are
  excluded from the library index (kept only for the oracle-document evaluation).
- **QuALITY** (Pang et al., 2022): annotations are CC BY 4.0 on the dataset repository. Its Gutenberg articles are public domain; its
  Slate and misc articles are not used for routing.
- **Models:** bge-small-en-v1.5 (MIT), the MS MARCO MiniLM cross-encoder (Apache 2.0), bge-reranker-v2-m3 (Apache 2.0),
  Qwen2.5-3B-Instruct for synopses (check its own licence; the 3B model is not under Apache 2.0).
- **Check each dataset card and model card yourself before redistributing anything derived from them.** The licence lines above are from
  memory of those pages and were not re-verified in this build.
- Folio's own code: licence to be added by the repository owner.

## Repository layout

| Path | What |
|---|---|
| `folio/contracts.py` | shared types and protocols |
| `folio/ingest/` | Gutenberg download, cleaning, chapters, chunks, embedders, Qdrant index, Postgres book repo, `/search`, `/books` |
| `folio/retrieval/` | routing, `TwoStageRetriever`, rerankers, RAPTOR, galaxy build |
| `folio/reader/` | Claude headless runner, readers, LangGraph ask graph, `/ask` |
| `folio/eval/` | dataset loaders, metrics, bootstrap CIs, runner, run stores, leaderboard, failure labels |
| `folio/mcp_server/` | MCP tools |
| `folio/db/`, `migrations/` | SQLAlchemy models and Alembic |
| `web/` | Next.js UI |
| `docs/VM_RUNBOOK.md` | the ordered VM steps |
| `docs/ORCHESTRATION.md`, `docs/plans/`, `docs/progress/` | how it was built, per-area progress notes |
