# UPA (uploads backend): progress

**Branch:** `folio/uploads-api`. **Status:** done, pending orchestrator review. Plan: `docs/plans/05_UPLOADS.md`.

## Built
- `folio/uploads/`: `config` (env limits read at call time), `session` (cookie, owner key = sha256(sid)[:32]),
  `scope` (owner filter rule), `guard` (SSRF URL guard), `extract` (sniff + txt/epub/docx/pdf extraction), `fetch`
  (Firecrawl v2 scrape), `caps` (Redis daily counters, fail closed, `MemoryRedis` for tests), `store` (rows, book
  ids, the one delete path, purge), `tasks` (`process_upload`, `purge_expired`).
- Routes: `folio/api/routers/uploads.py` (`/session`, `/uploads`, `/uploads/url`, `/uploads/{id}` GET and DELETE);
  `folio/api/limits.py` (ASGI body cap on POST `/uploads*`, while streaming).
- Existing routes: `/books`, `/books/{id}`, `/passage`, `/citations`, `/search`, `/ask` honour the owner; `/galaxy`
  and `/eval/*` untouched. Retrieval (`QdrantRetriever`, `TwoStageRetriever`, `BookRouter`) filters passages, the
  `books` routing collection and `fetch_books` by owner; `index_chunks` / `index_books` take `owner`.
- DB: `uploads` table, `books.owner` + `books.uploaded`, Postgres sequence `upload_book_id_seq` (starts at
  `UPLOAD_BOOK_ID_BASE`), migration `0003_uploads`. `BookRepo.list(owner=)` and `BookRepo.delete`.
- Worker: queue `uploads`, task routes, hourly beat `purge-expired-uploads`.
- Infra: compose env + `extra_hosts` (api and worker), worker command `-Q ingest,embed,eval,uploads -B`, Dockerfile
  CMD the same, nginx `^~ /api/uploads` (22m, unbuffered request) and `X-Forwarded-Proto`, `.env.example`.
- Docs: API section of `docs/GUIDE.md`.
- Tests: `tests/uploads/` (guard, extract, api: 109 tests in that folder). Full suite below.

## Not built
- Nothing in the plan left out (the Web section is UPW's).
- No per-IP limit: a client that drops the cookie shares one "anon" answer bucket (and the global cap); uploads need a
  cookie by design.

## Deviations and decisions
- **Scope "mine only" travels in `owner`.** The contract's `Retriever.retrieve` has one `owner` parameter, so
  `scope=mine` is encoded as `owner="mine:<key>"`, `all` = `"<key>"`, `library` = `None` (`folio/uploads/scope.py`).
  Not a contract change; if the orchestrator prefers a `scope` parameter, `scope.resolve` and `owner_filter` are the
  only two places.
- `ask_events(graph, request, owner=None)` gained an `owner` argument; the graph passes `owner=` to the retriever
  only when it is set, so retrievers that predate uploads (and eval fakes) keep working.
- The link fetcher is a new small function (`folio/uploads/fetch.py`), not `FirecrawlDownloader`: the downloader
  asks only for `rawHtml` and drops the metadata, and we need markdown, `contentType`, `sourceURL` and `title`.
- `ErrorEvent(code="rate_limited")` is produced by a `RateLimited` exception raised from a metering wrapper around
  the reader (`MeteredReader` in `ask.py`), so the cap counts exactly the calls that reach the reader.
- Ask requests with no cookie count against one shared `anon` per-session bucket (plus the global cap).
- The upload-per-day counter is checked before storing and incremented after the file passes the content check
  (rejected files do not use up the day). A counter that cannot be read returns `503`.
- Qdrant `owner` keyword index is created on new collections and by the upload task (`ensure_owner_index`,
  idempotent), so existing production collections get it on the first upload. Filters work without it, just slower.
- Local (in-memory / on-disk) Qdrant ignores payload indexes and logs a UserWarning; same as the existing `book_id` index.

## Tests
`PYTHONPATH=. ../../.venv/Scripts/python -m pytest`: 244 passed, 1 skipped, 1 failed (the known one below). Known failing before and
after this branch, not mine: `tests/api/test_contract.py::test_ts_types_mirror_contract_fields` (the TS `Book` type in
`web/` lacks `uploaded`; UPW adds it). Existing tests that call `/ask` now override `get_counters` with in-memory counters.
`ruff` is not in the shared venv; I ran ruff 0.11.8 from a scratch install: no findings in files I touched (6
pre-existing findings elsewhere in `folio/eval`, `tests/api`, `tests/ingest`, `tests/integration`).

## Needs from orchestrator
1. **Dependency:** `pypdf==5.4.0` added to `pyproject.toml` dependencies. Add the wheel (`pypdf-5.4.0-py3-none-any.whl`,
   pure Python, no other dependency) to `wheelhouse/` before rebuilding the images.
2. **Migration:** run `alembic upgrade head` (0003) before starting the new api/worker. It creates the sequence on Postgres only.
3. **Env / compose:** merge `docker-compose.yml`, `Dockerfile`, `docker/nginx/default.conf`, `.env.example`. Defaults
   need no `.env` changes. Set `FIRECRAWL_BASE_URL=` (empty) in `.env` to disable links. Worker must stay a single
   replica (`-B`). Restart nginx (new config) and rebuild the `folio-worker:local` image (api uses it too).
4. **Firecrawl reachability:** from inside the containers, `host.docker.internal:3002` must reach the Firecrawl stack
   (it listens on the host). Verify with the first link upload. Residual SSRF risk is DNS rebinding inside Firecrawl;
   run Firecrawl on a network that cannot reach internal services.
5. **Qdrant:** nothing to do; the `owner` payload index is created on the first upload. Optionally create it earlier:
   `PUT /collections/{chunks,books}/index` with `{"field_name":"owner","field_schema":"keyword"}`.
6. **Data volume:** uploads live in `/app/data/uploads` on the shared `app_data` volume (api writes, worker reads, both uid 1000).
7. `web/`'s TS `Book` type needs `uploaded?: boolean` (UPW) to make `test_ts_types_mirror_contract_fields` pass.
