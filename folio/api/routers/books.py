"""Owner: B1. See docs/ORCHESTRATION.md. GET /books, /books/{id}, /books/{id}/passage."""
from fastapi import APIRouter, Depends, HTTPException, Query, Request

from folio.contracts import UPLOAD_BOOK_ID_BASE
from folio.ingest.deps import get_repo
from folio.ingest.repo import BookRepo
from folio.uploads.scope import visible
from folio.uploads.session import optional_owner

router = APIRouter()
MAX_PASSAGE_CHARS = 20_000


def check_visible(repo: BookRepo, book_id: int, owner: str | None) -> None:
    """404 for an upload the caller does not own. Only ids in the upload range can be uploads."""
    if book_id >= UPLOAD_BOOK_ID_BASE:
        rec = repo.get(book_id)
        if rec is None or not visible(rec.owner, owner):
            raise HTTPException(404, f"no book {book_id}")


@router.get("")
def list_books(request: Request, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=500),
               repo: BookRepo = Depends(get_repo)):
    items, total = repo.list(offset, limit, optional_owner(request))
    return {"items": [b.model_dump() for b in items], "total": total, "offset": offset, "limit": limit}


@router.get("/{book_id}")
def get_book(book_id: int, request: Request, repo: BookRepo = Depends(get_repo)):
    rec = repo.get(book_id)
    if rec is None or not visible(rec.owner, optional_owner(request)):     # another session's upload: 404, not 403
        raise HTTPException(404, f"no book {book_id}")
    return {"book": rec.book.model_dump(), "chapters": [c.model_dump() for c in rec.chapters],
            "stats": {"n_chapters": len(rec.chapters), "n_chunks": rec.book.n_chunks,
                      "n_tokens": rec.book.n_tokens, "sha256": rec.sha256, "status": rec.status}}


@router.get("/{book_id}/passage")
def get_passage(book_id: int, request: Request, start: int = Query(ge=0), end: int = Query(ge=1),
                repo: BookRepo = Depends(get_repo)):
    check_visible(repo, book_id, optional_owner(request))
    text = repo.text(book_id)
    if text is None:
        raise HTTPException(404, f"no book {book_id}")
    if end <= start or end > len(text):
        raise HTTPException(422, f"need 0 <= start < end <= {len(text)}")
    if end - start > MAX_PASSAGE_CHARS:
        raise HTTPException(422, f"passage longer than {MAX_PASSAGE_CHARS} chars")
    return {"book_id": book_id, "start": start, "end": end, "text": text[start:end]}
