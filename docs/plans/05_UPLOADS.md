# Plan 05: session uploads (files and links)

Status: approved by the user 2026-12-01. Two agents build it in parallel: **UPA** (backend) and **UPW** (web).
Read `docs/ORCHESTRATION.md` (section "Wave: uploads") for branches, worktrees and file ownership.
Types are fixed in `folio/contracts.py` (section "Session uploads"); only the orchestrator edits it.

## What the user decided

- **Anonymous sessions that expire.** No sign-up. A browser gets a session cookie on first contact. Its uploads
  are deleted after `UPLOAD_TTL_DAYS` (default 7).
- **Uploads are private to the uploading session.** Another session never sees them in `/books`, `/search`,
  `/ask`, the reader, the galaxy or anywhere else. Uploads never enter evals, the leaderboard or the galaxy.
- **A daily Claude cap per session**, plus a global daily cap. Past the cap, `/ask` still streams retrieval, then
  ends with an error event `code: "rate_limited"`, and no Claude call is made.
- Links are fetched by the self-hosted **Firecrawl** (`FIRECRAWL_BASE_URL`, v2 API), the same way
  `folio.ingest.gutenberg.FirecrawlDownloader` already does.

## Behaviour

### Session

- Cookie `folio_sid`: 32 random bytes, urlsafe base64 (`secrets.token_urlsafe(32)`). `HttpOnly`, `SameSite=Lax`,
  `Path=/`, `Max-Age` = TTL. Add `Secure` when the request came over HTTPS (`X-Forwarded-Proto: https` from nginx).
- **Owner key** = `sha256(sid).hexdigest()[:32]`. Only the owner key is stored anywhere (Postgres, Qdrant payloads,
  file paths, Redis keys, logs). The raw sid is never stored or logged.
- A FastAPI dependency `current_owner(request, response)` reads the cookie, or creates one and sets it. Every route
  that reads user-visible data takes the owner from it. Routes that only read the shared library keep working with
  no cookie.
- `GET /session` returns `SessionInfo` and sets the cookie if missing.

### Endpoints (all under nginx `/api`)

| Route | Body | Result |
|---|---|---|
| `GET /session` | | `SessionInfo` |
| `POST /uploads` | multipart, field `file` | `202 Upload` (status `queued`) |
| `POST /uploads/url` | `UrlUploadRequest` | `202 Upload` |
| `GET /uploads` | | `list[Upload]`, newest first, this session only |
| `GET /uploads/{id}` | | `Upload`; `404` if it belongs to another session (never `403`: do not confirm it exists) |
| `DELETE /uploads/{id}` | | `204`; removes the row, the stored file, the book, its chunks and its Qdrant points |

Errors return `{"detail": "<one plain sentence>"}` saying what happened and whether retrying helps:
`400` (unsupported type, unreadable file, blocked or malformed URL), `413` (too large), `429` (upload limit),
`503` (links disabled because `FIRECRAWL_BASE_URL` is unset).

Existing routes change like this:
- `/books` and `/books/{id}`: the shared library plus this session's ready uploads (`Book.uploaded = True`).
  `/books/{id}` of another session's upload is `404`. The same rule applies to `/books/{id}/passage` and
  `/books/{id}/citations`.
- `/search` and `/ask`: pass `owner` to `Retriever.retrieve`. `AskRequest.scope`: `all` (default) = library plus
  mine, `library` = shared only, `mine` = my uploads only. Routing (the `books` collection) obeys the same filter.
- `/galaxy`, `/eval/*`: unchanged, shared library only.

### Limits (env, with defaults)

| Env | Default | Meaning |
|---|---|---|
| `UPLOAD_MAX_BYTES` | `20971520` (20 MB) | per file; also nginx `client_max_body_size` for `/api/uploads` |
| `UPLOADS_PER_SESSION` | `10` | live uploads |
| `UPLOADS_PER_DAY` | `5` | new uploads per session per UTC day |
| `UPLOAD_TTL_DAYS` | `7` | |
| `ASKS_PER_SESSION_PER_DAY` | `20` | Claude answers per session per UTC day |
| `ASKS_GLOBAL_PER_DAY` | `300` | all sessions together |
| `FIRECRAWL_BASE_URL` | unset | link uploads disabled when unset; compose sets `http://host.docker.internal:3002` with `extra_hosts: host.docker.internal:host-gateway` |

Counters live in Redis (`INCR` with a 2-day expiry, keys `folio:asks:<owner>:<YYYY-MM-DD>`,
`folio:asks:global:<date>`, `folio:uploads:<owner>:<date>`). **Fail closed:** if Redis is unreachable, no Claude
call is made (emit `rate_limited`) and uploads return `503`. Only a call that actually reaches the reader counts
(not cache hits, not "no evidence" short-circuits).

### Accepted inputs

- Files: `.txt`, `.epub`, `.pdf`, `.docx`. Check the content, not only the extension: epub and docx are zip
  files with the expected entries, pdf starts with `%PDF-`, txt decodes as UTF-8 (fallback cp1252) with no NUL
  bytes. Reject anything else with a `400` that names the accepted types.
- Text extraction with the standard library wherever possible (no new heavy dependencies):
  - `.txt`: as is; strip a Gutenberg header/footer if present (`clean_gutenberg` already does).
  - `.epub`: zip, read `META-INF/container.xml`, then the OPF, then the spine order, then the XHTML to text
    with `html.parser`. Title and author from the OPF metadata.
  - `.docx`: zip, read `word/document.xml`; paragraphs from `w:p`, text from `w:t`. Title from
    `docProps/core.xml` when present.
  - `.pdf`: `pypdf` (the one new dependency, pinned; add it to `pyproject.toml` under the main deps and tell the
    orchestrator in your progress file so the wheelhouse is updated). Title and author from PDF metadata. A PDF
    with no extractable text (scanned) fails with "This PDF has no text layer (it is probably scanned)".
- Links: `http`/`https` only, port 80/443 (or none), no credentials in the URL, host resolves only to public
  addresses (see the URL guard). Fetched with Firecrawl `POST /v2/scrape`, `formats: ["markdown", "rawHtml"]`:
  `text/plain` responses use `rawHtml` unchanged; anything else uses `markdown` with images and link targets
  stripped. Title from the scrape metadata `title`, else the URL.
- Fallback title: the filename without extension.
- A text shorter than 500 characters after extraction fails with "Not enough text to index".

### URL guard (security, must have tests)

One function, used both by the API before queueing and by the worker before fetching:
- Reject non-http(s) schemes, userinfo, ports other than 80/443, and IP literals in private, loopback,
  link-local, multicast, reserved, unspecified and CGNAT (100.64.0.0/10) ranges, IPv4 and IPv6, including
  IPv4-mapped IPv6. Reject `localhost` and names ending in `.local`, `.internal`, `.localhost`.
- Resolve the host (`socket.getaddrinfo`) and reject if **any** address is non-public.
- After Firecrawl returns, check the final URL it reports (`metadata.sourceURL` / `metadata.url`) with the same
  guard; reject the upload if the final URL fails.
- Residual risk (document it in the code): Firecrawl resolves DNS itself, so DNS rebinding between our check and
  its fetch is not fully closed. Firecrawl should run on a network that cannot reach internal services.
- Reference implementation: `_is_public_host` in
  `C:/Users/iyino/Videos/Video-gen-pipline/tools/page_screenshot.py` (read it; copy the idea, not the file).

### Processing (Celery, queue `uploads`)

1. API stores the file under `/app/data/uploads/<owner>/<upload_id>/original<ext>` (or nothing for a URL), inserts
   the row (`queued`), and enqueues `folio.uploads.tasks.process_upload(upload_id)`. The worker's `-Q` list gains
   `uploads`.
2. The task sets the status as it goes (`fetching` for URLs, then `reading`, then `indexing`, then `ready`), or
   `failed` with one plain sentence (never a traceback; log the traceback).
3. Book id = `UPLOAD_BOOK_ID_BASE` + a Postgres sequence. Insert the book and its text through the existing book
   repo with `uploaded = True` and the owner; chunk and embed exactly like Gutenberg books (`prepare`, the same
   embedder and model cache as ingest: `FOLIO_MODEL_CACHE`, offline).
4. Qdrant `chunks` points carry `owner` in the payload (shared-library points have no `owner`). Also upsert a point
   into the `books` routing collection with `owner` and the no-LLM synopsis (title + author + opening text), so
   routing can pick uploads.
5. Filter rule everywhere (search, routing, rerank inputs, passage fetches):
   `owner is None` → only points without `owner`; `scope=all` → no `owner` OR `owner == key`;
   `scope=mine` → `owner == key`; `scope=library` → no `owner`. Use Qdrant `IsEmptyCondition` for "no owner".
   Create a keyword payload index on `owner` in both collections.

### Expiry

A Celery beat schedule (run beat inside the worker with `-B`, single worker replica) runs
`folio.uploads.tasks.purge_expired` hourly: delete rows past `expires_at`, their files, books, chunk rows and
Qdrant points (filter by `book_id`). The same delete function backs `DELETE /uploads/{id}`.

### Database

New table `uploads` (id text pk, owner text indexed, kind, source, status, error, book_id int null, title, author,
bytes, created_at timestamptz, expires_at timestamptz indexed). `books` gains `owner text null` (indexed) and
`uploaded bool default false`. One Alembic migration `0003_uploads`. A book id sequence starting at
`UPLOAD_BOOK_ID_BASE`.

### Tests (no network, no Claude, no model download; fakes like the existing tests)

- URL guard: private, loopback, link-local, metadata `169.254.169.254`, CGNAT, IPv6 `::1`, `fc00::/7`, IPv4-mapped,
  `localhost`, `.internal`, a port, userinfo, a scheme; a public address passes (patch `getaddrinfo`); a final URL
  that fails the guard fails the upload.
- File sniffing and extraction for each type (build tiny epub and docx zips in the test; a tiny PDF fixture).
- Isolation: session A uploads; session B gets `404` on the upload, the book and its passage, and the book is absent
  from B's `/books`, `/search` and routing. No cookie = shared library only.
- Caps: the 21st ask of a session emits `rate_limited` and never calls the reader (FakeRunner call count); the
  global cap; Redis down = fail closed; upload limits return `429`; too large `413`.
- Expiry: `purge_expired` removes rows, files and Qdrant points (in-memory Qdrant).
- Evals still read only shared-library points.

## Web (UPW)

- Sidebar, group "Library": add **My uploads** (`/uploads`) after Books. Same Control Room components
  (`docs/CONTROL_ROOM_UI.md`); one primary button per view.
- `/uploads` page:
  - Page header "My uploads", one line: "Only this browser can see them. They are deleted after N days."
  - Panel "Add": a drop zone that also opens a file picker (`accept` from `limits.accepted`), and a URL field with
    an **Add link** button. The link field is hidden with a one-line note when `links_enabled` is false.
  - A limits line in mono: "3 of 10 uploads · 2 of 5 today · 17 answers left today".
  - Panel "Uploads": a table with source (filename or URL), type chip (file/link), status (OrbStatus while
    `queued`/`fetching`/`reading`/`indexing`; "Ready" or the error sentence), expires ("in 6 days"), and actions:
    Open (reader, when ready), Ask (Ask page with that book selected), Delete (secondary, confirm first).
  - Poll `GET /uploads` every 2 s while any upload is in progress; stop when none is.
  - Map `400/413/429/503` details to the existing ErrorNote pattern.
- Ask page: a scope control (Library / My uploads / Both, default Both) sent as `scope`; the book picker includes
  ready uploads marked "yours". When the stream ends with `code: "rate_limited"`, show the retrieved passages and
  a notice: "Daily answer limit reached for this browser. Search results are shown; answers resume tomorrow."
- Books page: uploads appear with a "yours" chip.
- All requests use same-origin `fetch` (cookies go automatically). Do not read or store the session id in JS.
- Mock API (`NEXT_PUBLIC_MOCK=1`): implement session, uploads (in memory, status advances on each poll), and the
  rate-limit ending, so Playwright runs offline.
- Playwright: upload a file and a link, see the statuses advance to Ready, open and delete; limits and error
  messages; rate-limited ask; no horizontal scroll at 375px on `/uploads`.
- Update `docs/GUIDE.md`'s page table (UPW owns that table only; UPA owns the API section of the guide).

## Done means

- Both agents: tests pass (`pytest`, `pnpm test`, Playwright mock), ruff/lint clean, progress file
  `docs/progress/UPA.md` / `UPW.md` lists what was built, what was not, and every deviation.
- The orchestrator then merges, updates the wheelhouse, rebuilds the images and tests it live.
