from fastapi.testclient import TestClient

from folio.api.app import create_app
from folio.api.routers import passages
from folio.api.routers.eval import get_store
from folio.eval.store import QResult, RunRecord


class QX(QResult):
    """What the runner has to record for the UI (see docs/progress/B5-api.md): per-stage timings, evidence spans."""
    timings_ms: dict = {}
    evidence: list = []


class MemStore:
    def __init__(self, runs):
        self.runs = {r.id: r for r in runs}

    def list_runs(self):
        return sorted((r.summary() for r in self.runs.values()), key=lambda r: (r.created_at, r.id), reverse=True)

    def get_run(self, rid, max_results=None):
        return self.runs.get(rid)


def ci(m):
    return {"mean": m, "lo": m - 0.1, "hi": m + 0.1, "n": 10}


def run(method, ds, results=(), recall=True, budget="4k"):
    metrics = {"f1": ci(0.3), "route@1": ci(0.5), "recall_proxy@10": ci(0.6)}
    if recall:
        metrics |= {f"recall_proxy@{k}": ci(k / 100) for k in (1, 3, 5)}
    return RunRecord(id=f"{method}-{ds}-{budget}", method=method, dataset=ds, budget=budget, created_at="2026-01-01T00:00:00",
                     seed=0, metrics=metrics, results=list(results))


def client(runs):
    app = create_app()
    app.include_router(passages.router)   # orchestrator adds this to create_app
    store = MemStore(runs)
    app.dependency_overrides[get_store] = lambda: store
    return TestClient(app)


def test_leaderboard_has_recall_curve_and_stage_samples():
    res = [QX(qid=f"q{i}", question="?", timings_ms={"route": 10 + i, "embed_query": 2, "passages": 5, "rerank": 30, "reader": 100, "total": 999})
           for i in range(3)]
    c = client([run("hybrid", "narrativeqa", res), run("bm25", "narrativeqa", [QX(qid="a", question="?")], recall=False)])
    lb = c.get("/eval/leaderboard", params={"budget": "4k"}).json()
    rows = {r["method"]: r for r in lb["rows"]}
    assert rows["hybrid"]["recall_curve"] == {"1": 0.01, "3": 0.03, "5": 0.05, "10": 0.6}
    assert rows["hybrid"]["stages"] == {"routing": [10, 11, 12], "retrieval": [7, 7, 7], "rerank": [30] * 3, "reader": [100] * 3}
    assert rows["bm25"]["recall_curve"] == {"10": 0.6} and "stages" not in rows["bm25"]       # nothing recorded: omitted
    assert c.get("/eval/leaderboard", params={"budget": "8k"}).json()["rows"] == []
    assert c.get("/eval/leaderboard", params={"budget": "9k"}).status_code == 422


def test_citations_overlap_margin_note():
    def ev(b, s, e):
        return {"book_id": b, "start_char": s, "end_char": e}
    res = [QX(qid="q1", question="Who?", evidence=[ev(11, 100, 200), ev(12, 0, 50)], correct=True),
           QX(qid="q2", question="Where?", evidence=[ev(11, 500, 600)], label="reader error"),
           QX(qid="q3", question="Old run", evidence=[])]
    c = client([run("hybrid", "narrativeqa", res)])
    got = c.get("/books/11/citations", params={"start": 150, "end": 160}).json()
    assert got["total"] == 1 and got["items"][0]["qid"] == "q1" and got["items"][0]["method"] == "hybrid"
    assert [i["qid"] for i in c.get("/books/11/citations", params={"start": 0, "end": 1000}).json()["items"]] == ["q1", "q2"]
    assert c.get("/books/11/citations", params={"start": 200, "end": 500}).json()["total"] == 0     # touching is not overlap
    assert c.get("/books/12/citations", params={"start": 0, "end": 10}).json()["items"][0]["qid"] == "q1"
    assert c.get("/books/11/citations").status_code == 422
