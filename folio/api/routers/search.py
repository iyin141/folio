"""Owner: B1. See docs/ORCHESTRATION.md. GET /search: hybrid (or bm25 / dense) passage search, no generation."""
from fastapi import APIRouter, Depends, HTTPException, Query, Request

from folio.contracts import Retriever
from folio.ingest.deps import get_retriever
from folio.uploads.session import optional_owner

router = APIRouter()
METHODS = ("hybrid", "bm25", "dense")


@router.get("/search")
def search(request: Request, q: str = Query(min_length=1, max_length=2000), method: str = "hybrid", k: int = Query(10, ge=1, le=100),
           book_id: int | None = None, retriever: Retriever = Depends(get_retriever)):
    if method not in METHODS:
        raise HTTPException(400, f"method must be one of {METHODS}")
    from folio.eval.registry import get_method
    cfg = get_method(method).model_copy(update={"top_k": k})
    owner = optional_owner(request)
    res = retriever.retrieve(q, cfg, book_id, owner=owner) if owner else retriever.retrieve(q, cfg, book_id)
    return {"query": q, "method": method, "k": k, "book_id": book_id, **res.model_dump()}
