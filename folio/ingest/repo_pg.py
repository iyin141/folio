"""Postgres BookRepo on B0's books / chapters tables plus book_texts (migration 0002).

Why the text lives in the database: the API container has no data volume shared with the worker, and the
passage / reader endpoints need the exact text the chunk offsets index into. A cleaned Gutenberg book is
about 0.3-1 MB, so 5,000 books is a few GB; Postgres compresses it (TOAST) and the nightly pg_dump already
backs it up. Same code runs on SQLite in tests."""
from __future__ import annotations

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from folio.contracts import Book, Chapter
from folio.db.models import Book as BookRow
from folio.db.models import BookText
from folio.db.models import Chapter as ChapterRow

from .repo import BookRecord

# BookRecord.status ("indexed" | "failed") <-> books.ingest_status ("pending" | "ingested" | "failed")
_TO_DB = {"indexed": "ingested", "failed": "failed"}
_FROM_DB = {v: k for k, v in _TO_DB.items()}


def _book(r: BookRow) -> Book:
    return Book(id=r.id, gutenberg_id=r.gutenberg_id, title=r.title, author=r.author, year=r.year,
                subjects=list(r.subjects or []), n_tokens=r.n_tokens, n_chunks=r.n_chunks, uploaded=bool(r.uploaded))


class PgBookRepo:
    def __init__(self, sessions: sessionmaker[Session]):
        self.S = sessions

    def save(self, rec: BookRecord, text: str) -> None:
        b = rec.book
        with self.S.begin() as s:
            s.merge(BookRow(id=b.id, gutenberg_id=b.gutenberg_id, title=b.title, author=b.author, year=b.year,
                            subjects=b.subjects, n_tokens=b.n_tokens, n_chunks=b.n_chunks,
                            ingest_status=_TO_DB.get(rec.status, "pending"), sha256=rec.sha256,
                            owner=rec.owner, uploaded=b.uploaded))
            s.flush()
            s.execute(delete(ChapterRow).where(ChapterRow.book_id == b.id))
            s.add_all(ChapterRow(book_id=b.id, idx=c.idx, title=c.title, start_char=c.start_char, end_char=c.end_char)
                      for c in rec.chapters)
            s.merge(BookText(book_id=b.id, text=text, info=rec.info))

    def get(self, book_id: int) -> BookRecord | None:
        with self.S() as s:
            r = s.get(BookRow, book_id)
            if r is None:
                return None
            chs = s.scalars(select(ChapterRow).where(ChapterRow.book_id == book_id).order_by(ChapterRow.idx)).all()
            t = s.get(BookText, book_id)
            return BookRecord(book=_book(r), sha256=r.sha256 or "", status=_FROM_DB.get(r.ingest_status, "failed"),
                              chapters=[Chapter(book_id=c.book_id, idx=c.idx, title=c.title, start_char=c.start_char,
                                                end_char=c.end_char) for c in chs],
                              info=dict(t.info or {}) if t else {}, owner=r.owner)

    def list(self, offset: int = 0, limit: int = 50, owner: str | None = None) -> tuple[list[Book], int]:
        vis = BookRow.owner.is_(None) if owner is None else or_(BookRow.owner.is_(None), BookRow.owner == owner)
        with self.S() as s:
            rows = s.scalars(select(BookRow).where(vis).order_by(BookRow.id).offset(offset).limit(limit)).all()
            return [_book(r) for r in rows], s.scalar(select(func.count()).select_from(BookRow).where(vis)) or 0

    def delete(self, book_id: int) -> None:
        with self.S.begin() as s:       # explicit: SQLite (tests) does not enforce the ON DELETE CASCADE
            s.execute(delete(BookText).where(BookText.book_id == book_id))
            s.execute(delete(ChapterRow).where(ChapterRow.book_id == book_id))
            s.execute(delete(BookRow).where(BookRow.id == book_id))

    def text(self, book_id: int) -> str | None:
        with self.S() as s:
            return s.scalar(select(BookText.text).where(BookText.book_id == book_id))


def import_json(src: str, dest: PgBookRepo) -> int:
    """Copy a JsonRepo directory (meta/*.json + text/*.txt, e.g. produced on Kaggle) into Postgres."""
    from .repo import JsonRepo
    repo, n = JsonRepo(src), 0
    for book_id in sorted(int(p.stem) for p in repo.meta.glob("*.json")):
        dest.save(repo.get(book_id), repo.text(book_id) or "")
        n += 1
    return n


if __name__ == "__main__":
    import sys

    from folio.db.session import session_factory
    if len(sys.argv) != 3 or sys.argv[1] != "import-json":
        raise SystemExit("usage: python -m folio.ingest.repo_pg import-json INGEST_DIR   (needs DATABASE_URL)")
    print(f"imported {import_json(sys.argv[2], PgBookRepo(session_factory()))} books")
