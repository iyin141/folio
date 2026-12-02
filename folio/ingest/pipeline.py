"""Ingest one or many books: fetch (registry) -> clean -> chapters -> chunks -> index -> repo."""
from __future__ import annotations

import logging
from pathlib import Path

from folio.contracts import Book

from . import index
from .embed import Embedder
from .gutenberg import MIRROR, CatalogEntry, Downloader, Registry, fetch_book
from .repo import BookRecord, BookRepo
from .text import clean_gutenberg, header_meta, prepare

log = logging.getLogger("folio.ingest")


def ingest_book(entry: CatalogEntry, raw: str, sha256: str, repo: BookRepo, client, emb: Embedder) -> str:
    """Idempotent by sha: returns "unchanged" when this exact text is already indexed, else "indexed"."""
    prev = repo.get(entry.id)
    if prev and prev.sha256 == sha256 and prev.status == "indexed" and index.count_book(client, entry.id) == prev.book.n_chunks:
        return "unchanged"
    _, info = clean_gutenberg(raw)
    p = prepare(raw, entry.id)
    index.ensure_collection(client, emb.dim, model=index.model_name(emb))
    index.delete_book(client, entry.id)                 # a changed text replaces the old points, never duplicates
    index.index_chunks(client, emb, p.chunks)
    meta = header_meta(raw) if entry.title.startswith("Gutenberg #") else {}      # stub entry: read the header
    book = Book(id=entry.id, gutenberg_id=entry.id, title=meta.get("title", entry.title),
                author=entry.author or meta.get("author"), subjects=entry.subjects,
                n_tokens=p.n_tokens, n_chunks=len(p.chunks))
    repo.save(BookRecord(book=book, sha256=sha256, status="indexed", chapters=p.chapters, info=info), p.text)
    return "indexed"


def ingest_many(entries: list[CatalogEntry], root: Path, repo: BookRepo, client, emb: Embedder,
                dl: Downloader, mirror: str | None = None, max_bytes: int | None = None) -> dict[str, int]:
    reg, stats = Registry(root / "registry.json"), {"indexed": 0, "unchanged": 0, "missing": 0, "failed": 0}
    for e in entries:
        try:
            rec = fetch_book(e.id, root, reg, dl, mirror or MIRROR, max_bytes)
            if rec is None:
                stats["missing"] += 1
                continue
            raw = (root / rec["path"]).read_text(encoding="utf-8", errors="replace")
            stats[ingest_book(e, raw, rec["sha256"], repo, client, emb)] += 1
        except Exception:                                # one bad book never stops the run
            log.exception("book %s failed", e.id)
            stats["failed"] += 1
    return stats
