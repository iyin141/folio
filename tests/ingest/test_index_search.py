import pytest
from fastapi.testclient import TestClient

from folio.api.app import create_app
from folio.contracts import BUDGET_TOKENS, MethodConfig, Retriever
from folio.ingest import index
from folio.ingest.deps import get_repo, get_retriever
from folio.ingest.embed import FakeEmbedder
from folio.ingest.gutenberg import CatalogEntry
from folio.ingest.pipeline import ingest_book
from folio.ingest.repo import JsonRepo
from folio.ingest.search import QdrantRetriever, register_with_eval
from folio.ingest.text import count_tokens
from qdrant_client import QdrantClient


@pytest.fixture
def env(tmp_path, fx):
    client, emb, repo = QdrantClient(":memory:"), FakeEmbedder(), JsonRepo(tmp_path)
    for gid, name in ((1, "modern"), (2, "parts")):
        raw = fx(name).replace("whales", "whales" if gid == 1 else "dragons")
        ingest_book(CatalogEntry(id=gid, title=f"Book {gid}", author="X"), raw, f"sha{gid}", repo, client, emb)
    return client, emb, repo


def test_collection_shape(env):
    client, _, _ = env
    info = client.get_collection("chunks")
    assert info.config.params.vectors["dense"].size == 384
    assert "bm25" in info.config.params.sparse_vectors
    assert info.points_count > 0
    p = client.scroll("chunks", limit=1)[0][0]
    assert set(p.payload) == {"book_id", "chapter_idx", "chunk_idx", "start_char", "end_char", "text", "emb_model"}


def test_idempotent_reingest(env, fx):
    client, emb, repo = env
    n = client.count("chunks").count
    e = CatalogEntry(id=1, title="Book 1")
    assert ingest_book(e, fx("modern"), "sha1", repo, client, emb) == "unchanged"
    assert client.count("chunks").count == n
    assert ingest_book(e, fx("modern") + "\nextra", "sha1-new", repo, client, emb) == "indexed"   # new sha replaces points
    assert index.count_book(client, 1) == repo.get(1).book.n_chunks


@pytest.mark.parametrize("name,legs", [("bm25", {"bm25"}), ("dense", {"dense"}), ("hybrid", {"fused", "bm25", "dense"})])
def test_methods_and_scores(env, name, legs):
    client, emb, repo = env
    from folio.eval.registry import get_method
    r = QdrantRetriever(client, emb)
    assert isinstance(r, Retriever)
    res = r.retrieve("whales ships sea", get_method(name).model_copy(update={"top_k": 5}))
    assert 1 <= len(res.hits) <= 5
    h = res.hits[0]
    assert h.chunk.book_id == 1                                   # book 2 says dragons
    got = {k for k in ("bm25", "dense", "fused") if getattr(h, k) is not None}
    assert got == legs and h.score == getattr(h, "fused" if name == "hybrid" else name)
    assert res.timings_ms["total"] > 0


def test_book_filter_and_budget(env):
    client, emb, _ = env
    r = QdrantRetriever(client, emb)
    res = r.retrieve("whales ships sea", MethodConfig(name="hybrid", top_k=50), book_id=2)
    assert res.hits and all(h.chunk.book_id == 2 for h in res.hits)
    res = r.retrieve("whales", MethodConfig(name="hybrid", top_k=50, budget="2k"))
    assert sum(count_tokens(h.chunk.text) for h in res.hits) <= BUDGET_TOKENS["2k"] or len(res.hits) == 1
    with pytest.raises(ValueError):
        r.retrieve("x", MethodConfig(name="none", sparse=False, dense=False))


def test_register_with_eval(env):
    from folio.eval import registry
    register_with_eval(*env[:2])
    try:
        assert isinstance(registry.get_retriever("hybrid", []), QdrantRetriever)
    finally:
        for n in ("bm25", "dense", "hybrid"):
            registry.RETRIEVERS.pop(n, None)


def test_api(env):
    client, emb, repo = env
    app = create_app()
    app.dependency_overrides[get_repo] = lambda: repo
    app.dependency_overrides[get_retriever] = lambda: QdrantRetriever(client, emb)
    c = TestClient(app)
    r = c.get("/search", params={"q": "whales ships", "k": 3}).json()
    assert 1 <= len(r["hits"]) <= 3 and r["method"] == "hybrid"
    assert all(h["chunk"]["book_id"] == 2 for h in c.get("/search", params={"q": "dragons", "book_id": 2}).json()["hits"])
    assert c.get("/search", params={"q": "x", "method": "nope"}).status_code == 400
    assert c.get("/search").status_code == 422
    b = c.get("/books", params={"limit": 1}).json()
    assert b["total"] == 2 and len(b["items"]) == 1 and b["items"][0]["id"] == 1
    d = c.get("/books/1").json()
    assert d["stats"]["n_chunks"] == b["items"][0]["n_chunks"] and len(d["chapters"]) >= 4
    assert c.get("/books/99").status_code == 404
    hit = r["hits"][0]["chunk"]
    p = c.get(f"/books/{hit['book_id']}/passage", params={"start": hit["start_char"], "end": hit["end_char"]})
    assert p.status_code == 200 and p.json()["text"] == hit["text"]          # offsets round-trip through the API
    for q in ({"start": 5, "end": 5}, {"start": 0, "end": 10**9}, {"start": 0, "end": 30000}, {"start": -1, "end": 4}):
        assert c.get("/books/1/passage", params=q).status_code == 422
    assert c.get("/books/99/passage", params={"start": 0, "end": 5}).status_code == 404
