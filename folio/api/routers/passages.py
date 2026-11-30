"""Owner: B5. GET /books/{id}/citations?start=&end=: eval questions whose retrieved evidence overlaps a passage span
of a book (Reader margin note). Needs `QResult.evidence` = [{book_id, start_char, end_char}] from the runner; runs
stored without it simply yield no matches."""
from fastapi import APIRouter, Depends, Query

from folio.api.routers.eval import get_store
from folio.eval.store import RunStore

router = APIRouter()
MAX_RESULTS = 100


def _span(e) -> tuple[int, int, int]:
    g = e.get if isinstance(e, dict) else (lambda k: getattr(e, k))
    return g("book_id"), g("start_char"), g("end_char")


@router.get("/books/{book_id}/citations")
def citations(book_id: int, start: int = Query(ge=0), end: int = Query(ge=1), store: RunStore = Depends(get_store)):
    out = []
    # ponytail: scans every stored run per request; index by book in the DB store if runs get large
    for s in store.list_runs():
        run = store.get_run(s.id)
        for r in (run.results if run else []):
            hit = [e for e in (getattr(r, "evidence", None) or [])
                   if _span(e)[0] == book_id and _span(e)[1] < end and _span(e)[2] > start]
            if hit:
                out.append({"run_id": s.id, "method": s.method, "dataset": s.dataset, "budget": s.budget, "qid": r.qid,
                            "question": r.question, "correct": r.correct, "label": r.label,
                            "evidence": [{"start_char": _span(e)[1], "end_char": _span(e)[2]} for e in hit]})
    return {"book_id": book_id, "start": start, "end": end, "total": len(out), "items": out[:MAX_RESULTS]}
