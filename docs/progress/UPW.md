# UPW: uploads web

## Built
- `/uploads` page (`web/app/uploads/page.tsx`): header with `ttl_days`, Add panel (drop zone that is a real file input behind a label, `accept` from `limits.accepted`; link field + Add link, replaced by a note when `links_enabled` is false), limits line, uploads table (OrbStatus while in progress, Ready tag, error sentence, expiry, Open / Ask / Delete with inline confirm). Polls `/uploads` every 2 s only while something is in progress. Oversize files are refused client-side with a plain message before any request.
- Sidebar: "My uploads" after Books.
- Ask page: "Search in" radios (Both default / Library / My uploads) sent as `scope`; the book picker lists ready uploads marked "(yours)" and follows the scope; `/?book=ID` preselects (used by the Ask action).
- `rate_limited` error event: passages stay, notice `data-testid="rate-limited"` with the spec text, no error box.
- Books page and reader header: "yours" chip / "your upload" instead of PG id.
- Types mirrored in `web/lib/types.ts` (`Book.uploaded`, `ErrorEvent.code`, `AskRequest.scope`, `Upload`, `UploadLimits`, `SessionInfo`, `UrlUploadRequest`).
- `ErrorNote` got a `plain` prop: shows the API's `detail` sentence as the headline (status code in the small line).
- Mock: `web/lib/mock/uploads.ts` + route handler (`GET /session`, `/uploads`, `/uploads/{id}`, `POST /uploads`, `POST /uploads/url`, `DELETE /uploads/{id}`); status advances one step per poll; ready uploads join `/books`, `/books/{id}` and ask. Triggers: a question containing "limit" or cookie `mock-limited=1` gives the rate-limited ending; cookie `mock-links-off=1` turns links off; a source name containing "bad" fails with "Not enough text to index".
- Playwright `web/e2e/uploads.spec.ts` (7 tests); `/uploads` added to the SHOTS screenshot run.
- `docs/GUIDE.md` page table: My uploads row, Ask scope.

## Not built
- Nothing from the spec left out. No dropped-file multi-select (first file only).

## Deviations
- Delete confirm is an inline "Delete this? Yes, delete / Keep it" in the row, not `window.confirm`.
- Mock per-day upload limit is 50 (the mock server is shared by all tests); max file 5 MB so the oversize test is fast.

## Needs from orchestrator
- None. Note for UPA: the web reads `detail` as a plain sentence for 400/413/429/503, and expects `GET /session` before any upload.
