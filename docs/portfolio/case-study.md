## Overview

Folio answers questions about books and shows its working. You ask a question about one book or the whole library; it picks the likely books, finds the passages, re-ranks them and streams an answer in which every claim points at a numbered passage you can open in the reader. Status: **in progress**. It runs on a cloud VM with a 762-book library and its first benchmark runs; it is not public yet.

## Problem

Question answering over a whole library is two retrieval problems at once: first find the right book among many, then the right passages inside a long novel. Most RAG demos skip the first step and hide the second. Folio makes both steps visible and measurable, so a wrong answer can be traced to routing, retrieval, re-ranking or the reader.

## Architecture

Books are fetched as plain text from the Project Gutenberg mirror (through a self-hosted Firecrawl when it is configured), cleaned, split into chapters and passages, and indexed in Qdrant with two vectors per passage: a dense embedding from the OpenAI embeddings API (through LangChain, embedded once and stored) and a local BM25 sparse vector. A question goes through a LangGraph pipeline: book routing (a per-book index plus votes from passage hits), hybrid passage search fused with reciprocal rank fusion, a MiniLM cross-encoder re-rank, a token budget, then a Claude reader called headless with a JSON schema so the answer must cite passage ids. FastAPI streams each step to a Next.js UI as server-sent events.

## Stack and why

- **FastAPI + server-sent events**: one stream carries the routing, retrieval, re-rank and answer steps, so the UI can show the trace live.
- **Qdrant (dense + sparse, RRF)**: hybrid search in one query; names and rare words come from BM25, paraphrases from the dense vectors.
- **LangGraph**: the ask pipeline is a graph of small steps that each emit an event.
- **Claude (headless CLI, Haiku) with a JSON schema**: structured answers with evidence ids and a confidence; no API key in the stack.
- **PostgreSQL, Redis + Celery, Langfuse**: book records and uploads, background ingest and clean-up jobs, traces.
- **Next.js 16 / React 19, deck.gl, ECharts**: the Ask trace, the reader, a 2D/3D map of the library and the leaderboard.
- **Docker Compose + nginx**: the whole stack runs locally as it will on the VM.

## Key features

- **Live retrieval trace**: routing cards, passage cards with BM25, dense, fused and re-rank scores, then the streamed answer with numbered citations that open the reader at the passage.
- **Two-stage routing**: a whole-library question is routed to a few books before passage search; the routed books and their scores are shown.
- **Honest answers**: when the passages do not contain the answer, the reader says so instead of guessing.
- **Private uploads**: a visitor can add a `.txt`, `.epub`, `.pdf` or `.docx` file or a link; uploads are private to that browser session, expire after 7 days, and links are checked against private and internal addresses before they are fetched.
- **Cost controls**: a daily answer cap per session plus a global cap; past it, the search results still show.
- **Benchmark harness**: NarrativeQA and QuALITY loaders, retrieval and answer metrics, and a leaderboard page, filled by the runs below.

## What I learned

Showing the retrieval trace changed how I debugged: most wrong answers were retrieval misses, not reader mistakes, and the trace made that obvious. I also learned to treat every user-supplied link as untrusted input, and to cap the cost of a model call per visitor before opening a demo to the public.

How it was checked (all run locally on 2026-12-01): 245 Python tests passed (1 skipped); the web end-to-end suite passed on mock data; and a live test against the running stack passed 26 of 26 checks covering uploads, links through Firecrawl, blocked private addresses, answers from an upload, and isolation between two sessions. The local library was 14 public-domain books (4,877 passages).

## Results (first runs, 2026-12-03/04, cloud VM)

Library: 762 books, 308,524 passages. Retrieval-only rows use the whole question sets (10,557 NarrativeQA, 2,086 QuALITY); re-ranking and answer rows use 200 questions per set, with Claude Haiku as the reader, at a 4,000-token budget. Recall is a proxy (a reference answer appears in the retrieved text).

| Method | Right book first | Recall proxy @10 | NarrativeQA F1 | QuALITY accuracy |
|---|---|---|---|---|
| BM25 | 0.522 | 0.123 | 0.055 | 0.385 |
| Dense | 0.436 | 0.124 | 0.051 | 0.240 |
| Hybrid | 0.552 | 0.137 | 0.052 | 0.390 |
| Two-stage, evidence reordered | 0.505 | 0.100 | 0.060 | 0.400 |
| Given the right book (upper bound) | 1.000 | 0.185 | 0.074 | 0.545 |

Routing columns for the re-ranked methods come from 200 questions, so their intervals are wide. Book summaries help routing: without them two-stage drops from 0.505 to 0.416 on NarrativeQA. The scores are low in absolute terms, and most failures are "right book, wrong passage": passage retrieval inside a long novel is the part to improve next. RAPTOR was not run.

## Links

- Code: https://github.com/iyin141/folio
