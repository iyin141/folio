"""Celery tasks, queue `uploads`: process_upload(upload_id) and the hourly purge_expired. The plain functions take
their dependencies as arguments (tests pass in-memory ones); with none given they build the production ones."""
from __future__ import annotations

import hashlib
import logging
from pathlib import Path

from folio.contracts import Book
from folio.db.models import Upload as UploadRow
from folio.ingest import index
from folio.ingest.repo import BookRecord
from folio.ingest.text import clean_gutenberg, header_meta, prepare
from folio.retrieval.routing import index_books, make_synopsis

from . import config, store
from .extract import ExtractError, check_length, ext_of, extract
from .guard import UrlRejected

log = logging.getLogger("folio.uploads")
GENERIC = "Something went wrong while indexing this upload. Try again, or try a different file."


def _deps(S=None, repo=None, client=None, emb=None, need_emb=True):
    from folio.ingest.deps import get_embedder, get_qdrant
    from folio.ingest.repo_pg import PgBookRepo
    if S is None:
        from folio.db.session import session_factory
        S = session_factory()
    return S, repo or PgBookRepo(S), client or get_qdrant(), emb or (get_embedder() if need_emb else None)


def process_upload(upload_id: str, *, S=None, repo=None, client=None, emb=None, http=None, resolve=None) -> str:
    """Returns the final status ("ready", "failed", or "gone" when the row was deleted meanwhile)."""
    S, repo, client, emb = _deps(S, repo, client, emb)
    with S() as s:
        r = s.get(UploadRow, upload_id)
        if r is None:
            return "gone"
        owner, kind, source = r.owner, r.kind, r.source
    book_id = None
    try:
        if kind == "url":
            from .fetch import scrape
            base = config.firecrawl_url()
            if not base:
                raise ExtractError("Links are not enabled on this server.")
            store.set_status(S, upload_id, "fetching")
            text, title = scrape(base, source, config.max_bytes(), http, resolve)
            ex_title, author = title, None
        else:
            store.set_status(S, upload_id, "reading")
            ext = ext_of(source)
            ex = extract(Path(store.upload_path(owner, upload_id)) / f"original{ext}", ext)
            text, ex_title, author = ex.text, ex.title, ex.author
        store.set_status(S, upload_id, "reading")
        check_length(clean_gutenberg(text)[0])
        title = (ex_title or header_meta(text).get("title") or Path(source).stem or source)[:300]
        author = author or header_meta(text).get("author")
        if not store.set_status(S, upload_id, "indexing"):
            return "gone"
        book_id = store.next_book_id(S)
        p = prepare(text, book_id)
        index.ensure_collection(client, emb.dim, model=index.model_name(emb))
        index.ensure_owner_index(client)
        index.index_chunks(client, emb, p.chunks, owner=owner)
        book = Book(id=book_id, title=title, author=author, n_tokens=p.n_tokens, n_chunks=len(p.chunks), uploaded=True)
        index_books(client, emb, [(book, make_synopsis(book, p.text))], owner=owner)
        repo.save(BookRecord(book=book, sha256=hashlib.sha256(p.text.encode()).hexdigest(), status="indexed",
                             chapters=p.chapters, info={"upload": True}, owner=owner), p.text)
        if not store.set_status(S, upload_id, "ready", book_id=book_id, title=title, author=author, error=None):
            store._delete_book(repo, client, book_id)       # deleted while indexing: leave nothing behind
            return "gone"
        return "ready"
    except (ExtractError, UrlRejected) as e:
        msg = str(e)
    except Exception:  # noqa: BLE001 - never a traceback to the user; the log keeps it
        log.exception("upload %s failed", upload_id)
        msg = GENERIC
    if book_id is not None:
        try:
            store._delete_book(repo, client, book_id)
        except Exception:  # noqa: BLE001
            log.exception("cleanup of book %s failed", book_id)
    store.set_status(S, upload_id, "failed", error=msg, book_id=None)
    return "failed"


def purge_expired(*, S=None, repo=None, client=None) -> int:
    S, repo, client, _ = _deps(S, repo, client, need_emb=False)
    n = store.purge_expired(S, repo, client)
    if n:
        log.info("purged %d expired uploads", n)
    return n


def _register() -> None:
    try:
        from folio import worker
    except Exception:                       # celery not installed
        return
    worker.app.task(name="folio.uploads.tasks.process_upload")(process_upload)
    worker.app.task(name="folio.uploads.tasks.purge_expired")(purge_expired)


_register()
