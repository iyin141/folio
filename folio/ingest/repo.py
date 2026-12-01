"""Book metadata persistence behind a small interface. JSON files now; the orchestrator wires B0's Postgres
implementation of the same interface at merge (books, chapters, ingest_jobs). Book text (cleaned, the text that
start_char/end_char index into) lives beside the metadata: Postgres would hold it as a column or blob store."""
from __future__ import annotations

from pathlib import Path
from typing import Protocol

from pydantic import BaseModel

from folio.contracts import Book, Chapter


class BookRecord(BaseModel):
    book: Book
    sha256: str
    status: str                  # "indexed" | "failed"
    chapters: list[Chapter] = []
    info: dict = {}
    owner: str | None = None     # session owner key for an upload; None = shared library


class BookRepo(Protocol):
    def save(self, rec: BookRecord, text: str) -> None: ...
    def get(self, book_id: int) -> BookRecord | None: ...
    def list(self, offset: int = 0, limit: int = 50, owner: str | None = None) -> tuple[list[Book], int]: ...
    def text(self, book_id: int) -> str | None: ...
    def delete(self, book_id: int) -> None: ...
    # list(owner=None) = shared library only; list(owner=key) = shared library plus that owner's uploads.


class JsonRepo:
    def __init__(self, root):
        self.meta, self.texts = Path(root) / "meta", Path(root) / "text"
        self.meta.mkdir(parents=True, exist_ok=True)
        self.texts.mkdir(parents=True, exist_ok=True)

    def save(self, rec: BookRecord, text: str) -> None:
        i = rec.book.id
        (self.texts / f"{i}.txt").write_text(text, encoding="utf-8", newline="")
        (self.meta / f"{i}.json").write_text(rec.model_dump_json(), encoding="utf-8")

    def get(self, book_id: int) -> BookRecord | None:
        p = self.meta / f"{book_id}.json"
        return BookRecord.model_validate_json(p.read_text("utf-8")) if p.exists() else None

    def list(self, offset: int = 0, limit: int = 50, owner: str | None = None) -> tuple[list[Book], int]:
        recs = [self.get(i) for i in sorted(int(p.stem) for p in self.meta.glob("*.json"))]
        books = [r.book for r in recs if r.owner is None or r.owner == owner]
        return books[offset:offset + limit], len(books)

    def delete(self, book_id: int) -> None:
        (self.texts / f"{book_id}.txt").unlink(missing_ok=True)
        (self.meta / f"{book_id}.json").unlink(missing_ok=True)

    def text(self, book_id: int) -> str | None:
        p = self.texts / f"{book_id}.txt"
        return p.read_text("utf-8") if p.exists() else None
