"""Fixture library -> ingest (fake embedder, in-memory Qdrant, DB repo) -> books index -> retriever -> eval runner
(fake reader) -> DB store -> /eval/runs through TestClient. No network, no models."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient

from folio.api.app import create_app
from folio.api.routers import eval as eval_router
from folio.db.session import session_factory
from folio.eval import registry
from folio.eval.datasets.models import Question
from folio.eval.fakes import FakeReader
from folio.eval.registry import get_method
from folio.eval.runner import run_eval
from folio.eval.store_pg import DbRunStore, default_store
from folio.ingest import deps
from folio.ingest.embed import FakeEmbedder
from folio.ingest.gutenberg import CatalogEntry
from folio.ingest.pipeline import ingest_book
from folio.ingest.repo_pg import PgBookRepo
from folio.retrieval.pipeline import TwoStageRetriever, register_methods
from folio.retrieval.rerank import FakeReranker
from folio.retrieval.routing import build_books_index

FIX = Path(__file__).parents[1] / "ingest" / "fixtures"


@pytest.fixture(autouse=True)
def _registry_restored():
    r = dict(registry.RETRIEVERS)
    yield
    registry.RETRIEVERS.clear()
    registry.RETRIEVERS.update(r)


def test_library_to_eval_api(db_url):
    client, emb, repo = QdrantClient(":memory:"), FakeEmbedder(), PgBookRepo(session_factory())
    for gid, name in ((11, "modern"), (12, "parts")):                 # Book.id = Gutenberg id
        with open(FIX / f"{name}.txt", encoding="utf-8", newline="") as f:   # Path.read_text(newline=) is 3.13+
            raw = f.read()
        raw = raw.replace("whales", "whales" if gid == 11 else "dragons")
        assert ingest_book(CatalogEntry(id=gid, title=f"Book {gid}", author="X"), raw, f"sha{gid}", repo, client, emb) == "indexed"
    assert build_books_index(repo, client, emb) == 2

    retriever = TwoStageRetriever(client, emb, FakeReranker())
    register_methods(retriever)
    qs = [Question(id="q1", dataset="narrativeqa", question="whales ships sea", references=["whales"], gold_gutenberg_id=11),
          Question(id="q2", dataset="narrativeqa", question="dragons fire", references=["dragons"], gold_gutenberg_id=12)]

    store = default_store()
    assert isinstance(store, DbRunStore)
    for m in ("hybrid", "two-stage", "oracle-book"):
        run = run_eval(retriever=registry.get_retriever(m, qs), reader=FakeReader(), method=get_method(m),
                       dataset="narrativeqa", questions=qs, budget="4k", resamples=20, reader_name="fake",
                       book_id_for=lambda gid: gid)
        store.save_run(run)
    oracle = store.get_run(next(r.id for r in store.list_runs() if r.method == "oracle-book"))
    assert [q.route_at1 for q in oracle.results] == [True, True] and oracle.n_reader == 2

    app = create_app()
    app.dependency_overrides[eval_router.get_store] = default_store
    api = TestClient(app)
    runs = api.get("/eval/runs").json()
    assert sorted(r["method"] for r in runs) == ["hybrid", "oracle-book", "two-stage"]
    detail = api.get(f"/eval/runs/{oracle.id}").json()
    assert detail["total"] == 2 and detail["results"][0]["qid"] == "q1" and detail["metrics"]["route@1"]["mean"] == 1.0
    assert api.get("/eval/runs/nope").status_code == 404

    app.dependency_overrides[deps.get_repo] = lambda: repo             # the same DB serves /books
    assert api.get("/books").json()["total"] == 2
    p = api.get("/books/11/passage", params={"start": 0, "end": 40}).json()
    assert p["text"] == repo.text(11)[:40]
