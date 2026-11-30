# B1 ingest - Phase 1

Branch `folio/ingest`. Status: **Phase 1 done**, with one gap: the 20-50 book smoke ran on 3 real books, not 20+
(the Gutenberg mirror stopped answering; details below). Tests: 63 passed in the worktree (29 new in tests/ingest,
34 existing).

## Commits
- Ingest: Gutenberg cleaning, chapter detection, chunking with exact offsets
- Ingest: Gutenberg source with ranged downloads, Qdrant index, passage retriever, CLI, tasks, /search and /books
- hf_fetch: 512 KiB ranged chunks (larger ones die with SSL record errors here)
- Ingest: mirror pglaf.org (valid TLS), --no-catalog smoke path, header title fallback
- Progress report B1 phase 1 (this file)

## Files (all inside B1 paths)
`folio/ingest/`: `gutenberg.py` (catalog parse, selection, ranged downloader, registry), `text.py` (clean, chapters,
chunking), `embed.py` (Embedder protocol, FastEmbed + Fake), `index.py` (Qdrant), `repo.py` (BookRepo + JsonRepo),
`pipeline.py`, `search.py` (QdrantRetriever), `deps.py`, `cli.py`, `tasks.py`, `hf_fetch.py`, `NEEDS.md`.
`folio/api/routers/search.py`, `folio/api/routers/books.py`. `tests/ingest/` (+ `fixtures/`: 4 Gutenberg variants).

## What was built
- **Source**: `pg_catalog.csv` parser (Text items only). Selection = required ids first (any language, stubbed if not
  in the catalog), then English top-N by an optional `id,downloads` file. **pg_catalog.csv has no download counts**,
  so without `--downloads` ranking falls back to ascending id (weak proxy). Required ids come from
  `--required-ids FILE` and/or `--eval-cache DIR` (B2's loaders, `routing_eligible` questions only).
- **Downloads**: 256 KiB `Range` chunks, per-chunk retry with backoff (transport errors, 429, 5xx), resume from
  `.part`, 1 request/s default, `registry.json` (status/sha256/bytes/url per id), `too_large` skip for smoke.
  Mirror = `https://gutenberg.pglaf.org` (official, valid TLS). `aleph.gutenberg.org` serves a mismatched
  certificate here and `www.gutenberg.org` returned 503 to scripted clients, so neither is the default. No HTML crawl.
- **Cleaning**: modern `*** START/END OF THE|THIS PROJECT GUTENBERG ***`, `***START` without space, 1990s
  `*END*THE SMALL PRINT`, `End of (the) Project Gutenberg's ...`; BOM and CRLF normalised. 4 fixture variants.
- **Chapters**: CHAPTER/BOOK/PART/VOLUME/LETTER etc. + roman or number, bare roman/number lines, PREFACE etc.;
  table-of-contents runs dropped (headings < 250 chars apart); bare "CHAPTER I." takes its subtitle line; fallback to
  30k-char sections when fewer than 3 headings. Chapters are contiguous and cover the whole text.
- **Chunks**: 400 tokens, 50 overlap, per chapter, never across one. Token = `\w+|[^\w\s]` (documented
  approximation; WordPiece runs about 1.2-1.3x this, so 400 stays under bge's 512). `text == book_text[start:end]`
  is tested on every fixture. No tiny tail chunk.
- **Qdrant**: collection `chunks`; `dense` 384-d cosine + int8 scalar quantization (q=0.99, always_ram); sparse `bm25`
  with IDF modifier; int `book_id` payload index; payload = exactly the Chunk fields; point id
  `book_id * 1_000_000 + chunk_idx`. Batches of 64. Idempotent by sha256 (unchanged = skip, changed = delete the
  book's points then re-upsert). fastembed `BAAI/bge-small-en-v1.5` and `Qdrant/bm25`, pinned in NEEDS.md.
- **Retriever** (`search.QdrantRetriever`, satisfies `contracts.Retriever`): bm25 / dense / hybrid from the
  MethodConfig flags; hybrid = server-side RRF over two prefetches, plus separate dense and bm25 queries so
  `Hit.bm25/dense/fused` are filled (a component score is None when the hit is outside that leg's top 50+).
  `book_id` filter; trim to `BUDGET_TOKENS[budget]` (top hit always kept). `register_with_eval(client, embedder)`
  registers factories for `bm25`, `dense`, `hybrid` through B2's public `register_retriever`; no edit in `folio/eval`.
- **Persistence**: `BookRepo` protocol (`save/get/list/text`) + `JsonRepo` (`meta/{id}.json`, `text/{id}.txt` = the
  cleaned text the offsets index into).
- **CLI**: `python -m folio.ingest.cli --n 500 [--required-ids F] [--eval-cache D] [--downloads F] [--smoke]
  [--no-catalog] [--qdrant-url U] [--model-cache D --offline] [--fake-embedder]`.
- **Celery** (`tasks.py`): `ingest_top`, `ingest_ids` are plain functions, registered as `folio.ingest.tasks.*` only if
  `folio.worker` exposes `celery_app` or `app`. Celery is never imported here.
- **API**: `GET /search?q&method=hybrid|bm25|dense&k&book_id`; `GET /books?offset&limit`; `GET /books/{id}`
  (chapters + stats); `GET /books/{id}/passage?start&end` (422 unless `0 <= start < end <= len` and span <= 20k chars;
  404 unknown book). Overridable dependencies `folio.ingest.deps.get_repo` / `get_retriever`. Models load on the
  first `/search` call, never at import.

## Smoke (this PC, in-process on-disk Qdrant; no Docker used)
- Models fetched with `hf_fetch` (Range requests; 4 MiB chunks failed with SSL record errors, 512 KiB works) and
  loaded with `HF_HUB_OFFLINE=1`, `local_files_only=True`: bge-small int8 ONNX 66 MB + bm25 stopword files.
- Ingested **3 real books** (ids 11, 12, 35): 347 chunks, 114,682 tokens, 14 / 14 / 17 chapters. Qdrant dir
  **2.8 MB** (local mode has no quantization; the plan's 0.55 GB for 1.4M chunks applies to a server).
- Retriever-call latency (warm, 8 queries, CPU, local-mode brute force over 347 chunks, includes query embedding):
  bm25 p50 20 ms, dense p50 9 ms, hybrid p50 59 ms (hybrid issues 3 Qdrant queries). Not representative of 1.4M
  chunks on a server; re-measure on the VM.
- The mirror then hung (connection timeouts, curl 100 s) and two further 8-9 minute runs added nothing. The ingest is
  resumable (registry + `.part`), so rerunning the same command finishes the smoke when the mirror answers:
  `python -m folio.ingest.cli --smoke --no-catalog --n 0 --required-ids IDS.txt --root data/ingest --model-cache data/models --offline`
- The 3 books carry stub titles ("Gutenberg #11"): this mirror's `-0.txt` has no `Title:` header and the 15 MB
  `pg_catalog.csv` download never finished (about one 256 KiB chunk per several minutes). With the catalog, title,
  author and subjects come from it. Catalog fetch is only tested against a mock transport so far.

## DEFERRED-VM (commands; repo root, venv active)
```
# 0. env
uv pip install -e . pytest==8.3.5 qdrant-client==1.14.2 fastembed==0.6.1
docker compose -p folio-ingest up -d qdrant        # B0's compose (6340 on this PC)
# 1. models (once)
python -m folio.ingest.hf_fetch /data/models Qdrant/bge-small-en-v1.5-onnx-q Qdrant/bm25
export HF_HUB_OFFLINE=1 FOLIO_MODEL_CACHE=/data/models QDRANT_URL=http://localhost:6333 FOLIO_INGEST_DIR=/data/ingest
# 2. ranking: build /data/downloads.csv (id,downloads) from a published dump (the catalog has none)
# 3. NarrativeQA / QuALITY caches from B2 into /data/eval, then 500 books:
python -m folio.ingest.cli --n 500 --eval-cache /data/eval --downloads /data/downloads.csv \
   --root $FOLIO_INGEST_DIR --qdrant-url $QDRANT_URL --model-cache /data/models --offline
# 4. 5,000 books: same with --n 5000 (resumable; embedding 1.4M chunks on CPU is slow, use the GPU run below)
```
**Kaggle/Colab GPU embedding + snapshot export (outline)**
1. GPU notebook, internet on: `pip install qdrant-client==1.14.2 fastembed-gpu==0.6.1`, clone the repo, `pip install -e .`.
2. Fetch phase: run `ingest_many` / the CLI with `--root /kaggle/working/ingest`; it is resumable across sessions.
3. Embed on GPU: `FastEmbedEmbedder` needs a `providers=["CUDAExecutionProvider"]` kwarg (not added yet, trivial) and
   a Qdrant server or `QdrantClient(path="/kaggle/working/qdrant")`; same `ingest_many` call. Synopses (Qwen2.5-3B)
   in the same notebook belong to B3b.
4. Export: with a Qdrant server in the notebook, `client.create_snapshot("chunks")`; download the `.snapshot`
   plus `ingest/meta` and `ingest/text`.
5. VM: `curl -X POST "$QDRANT_URL/collections/chunks/snapshots/upload?priority=snapshot" -F snapshot=@chunks.snapshot`,
   then unpack meta/text into `$FOLIO_INGEST_DIR`.

## Open questions
- Popularity ranking source: no download counts in the catalog and no gutenberg.org page crawling. A published dump
  with counts, or accept ascending id?
- Local-mode Qdrant ignores quantization and payload indexes; confirm the int8 size on a server at 500 books.
- Postgres mapping for `BookRecord` (sha256, status, info, chapters): B0 at merge.

## Needs from orchestrator
1. `pyproject.toml`: add `qdrant-client==1.14.2` and `fastembed==0.6.1` (optional group `ingest`; see `folio/ingest/NEEDS.md`).
2. Wire a Postgres `BookRepo` (same 4 methods) via `app.dependency_overrides[get_repo]`; call
   `register_with_eval(client, embedder)` at app/CLI start so the eval runner finds bm25/dense/hybrid.
3. B0's `folio/worker.py` should expose `celery_app` (or `app`) and route `folio.ingest.tasks.*` to queue `ingest`;
   `tasks.py` attaches itself on import.
4. Contract: `Book.year` stays None (catalog has only the release date); `Book` has no sha/status fields, so they
   live in `BookRecord`.
