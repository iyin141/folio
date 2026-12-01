"""Upload rows, book id allocation, and the one delete path (API DELETE and the hourly purge both use it)."""
from __future__ import annotations

import logging
import re
import shutil
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, sessionmaker

from folio.contracts import UPLOAD_BOOK_ID_BASE, Upload
from folio.db.models import Book as BookRow
from folio.db.models import Upload as UploadRow

from . import config

log = logging.getLogger("folio.uploads")
_HEX = re.compile(r"^[0-9a-f]{32}$")


def now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).isoformat()


def to_model(r: UploadRow) -> Upload:
    return Upload(id=r.id, kind=r.kind, source=r.source, status=r.status, error=r.error, book_id=r.book_id,
                  title=r.title, author=r.author, bytes=r.bytes, created_at=_iso(r.created_at),
                  expires_at=_iso(r.expires_at))


def upload_path(owner: str, upload_id: str):
    """<upload dir>/<owner>/<id>. Both parts are hex we generated; anything else is refused, so a path never
    contains client input."""
    if not (_HEX.match(owner) and _HEX.match(upload_id)):
        raise ValueError("bad upload path")
    return config.upload_dir() / owner / upload_id


def create(S: sessionmaker[Session], row_id: str, owner: str, kind: str, source: str, size: int | None) -> Upload:
    t = now()
    with S.begin() as s:
        r = UploadRow(id=row_id, owner=owner, kind=kind, source=source, status="queued", bytes=size,
                      created_at=t, expires_at=t + timedelta(days=config.ttl_days()))
        s.add(r)
        s.flush()
        return to_model(r)


def get(S, upload_id: str, owner: str) -> Upload | None:
    """None for a missing upload AND for another owner's (the API answers both with 404)."""
    with S() as s:
        r = s.get(UploadRow, upload_id)
        return to_model(r) if r is not None and r.owner == owner else None


def list_for(S, owner: str) -> list[Upload]:
    with S() as s:
        rows = s.scalars(select(UploadRow).where(UploadRow.owner == owner, UploadRow.expires_at > now())
                         .order_by(UploadRow.created_at.desc())).all()
        return [to_model(r) for r in rows]


def count_live(S, owner: str) -> int:
    with S() as s:
        return s.scalar(select(func.count()).select_from(UploadRow)
                        .where(UploadRow.owner == owner, UploadRow.expires_at > now())) or 0


def set_status(S, upload_id: str, status: str, **fields) -> bool:
    """False when the row is gone (deleted while it was being processed)."""
    with S.begin() as s:
        r = s.get(UploadRow, upload_id)
        if r is None:
            return False
        r.status = status
        for k, v in fields.items():
            setattr(r, k, v)
        return True


def next_book_id(S) -> int:
    with S.begin() as s:
        if s.bind.dialect.name == "postgresql":
            return s.execute(text("SELECT nextval('upload_book_id_seq')")).scalar_one()
        top = s.scalar(select(func.max(BookRow.id)))     # SQLite (tests): no sequences
        return max(top or 0, UPLOAD_BOOK_ID_BASE - 1) + 1


def drop_row(S, upload_id: str) -> None:
    with S.begin() as s:
        r = s.get(UploadRow, upload_id)
        if r is not None:
            s.delete(r)


def delete_upload(S, repo, client, upload_id: str) -> bool:
    """Row, stored file, book, chunk rows and Qdrant points. Idempotent; False when the row did not exist."""
    with S() as s:
        r = s.get(UploadRow, upload_id)
        if r is None:
            return False
        owner, book_id = r.owner, r.book_id
    if book_id is not None:
        _delete_book(repo, client, book_id)
    try:
        shutil.rmtree(upload_path(owner, upload_id), ignore_errors=True)
    except ValueError:
        log.warning("upload %s has an unexpected path; files left alone", upload_id)
    with S.begin() as s:
        r = s.get(UploadRow, upload_id)
        if r is not None:
            s.delete(r)
    return True


def _delete_book(repo, client, book_id: int) -> None:
    from qdrant_client import models as m

    from folio.ingest import index
    from folio.retrieval.routing import BOOKS
    if client.collection_exists(index.COLLECTION):
        index.delete_book(client, book_id)
    if client.collection_exists(BOOKS):
        client.delete(BOOKS, m.PointIdsList(points=[book_id]), wait=True)
    repo.delete(book_id)


def purge_expired(S, repo, client, at: datetime | None = None) -> int:
    t = at or now()
    with S() as s:
        ids = list(s.scalars(select(UploadRow.id).where(UploadRow.expires_at <= t)))
    n = 0
    for i in ids:
        try:
            n += delete_upload(S, repo, client, i)
        except Exception:  # noqa: BLE001 - one bad row never stops the purge
            log.exception("purge of upload %s failed", i)
    return n
