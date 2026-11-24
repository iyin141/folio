"""Owner: B1. See docs/ORCHESTRATION.md. GET /books, /books/{id}, /books/{id}/passage."""
from fastapi import APIRouter, Depends, HTTPException, Query

from folio.ingest.deps import get_repo
from folio.ingest.repo import BookRepo

router = APIRouter()
MAX_PASSAGE_CHARS = 20_000


@router.get("")
def list_books(offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=500), repo: BookRepo = Depends(get_repo)):
    items, total = repo.list(offset, limit)
    return {"items": [b.model_dump() for b in items], "total": total, "offset": offset, "limit": limit}


@router.get("/{book_id}")
def get_book(book_id: int, repo: BookRepo = Depends(get_repo)):
    rec = repo.get(book_id)
    if rec is None:
        raise HTTPException(404, f"no book {book_id}")
    return {"book": rec.book.model_dump(), "chapters": [c.model_dump() for c in rec.chapters],
            "stats": {"n_chapters": len(rec.chapters), "n_chunks": rec.book.n_chunks,
                      "n_tokens": rec.book.n_tokens, "sha256": rec.sha256, "status": rec.status}}


@router.get("/{book_id}/passage")
def get_passage(book_id: int, start: int = Query(ge=0), end: int = Query(ge=1), repo: BookRepo = Depends(get_repo)):
    text = repo.text(book_id)
    if text is None:
        raise HTTPException(404, f"no book {book_id}")
    if end <= start or end > len(text):
        raise HTTPException(422, f"need 0 <= start < end <= {len(text)}")
    if end - start > MAX_PASSAGE_CHARS:
        raise HTTPException(422, f"passage longer than {MAX_PASSAGE_CHARS} chars")
    return {"book_id": book_id, "start": start, "end": end, "text": text[start:end]}
