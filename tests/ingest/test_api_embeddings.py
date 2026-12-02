import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding

from folio.ingest.embed import FakeEmbedder, LangChainEmbedder, QueryCache, make_embedder, model_name
from folio.ingest.index import ensure_collection, index_chunks, make_client
from folio.contracts import Chunk


class Counting(DeterministicFakeEmbedding):
    docs_calls: list = []
    query_calls: int = 0

    def embed_documents(self, texts):
        self.docs_calls.append(len(texts))
        return super().embed_documents(texts)

    def embed_query(self, text):
        self.query_calls += 1
        return super().embed_query(text)


class Sparse:
    def sparse(self, texts):
        return [([1], [1.0]) for _ in texts]

    def sparse_query(self, text):
        return [1], [1.0]


def emb(tmp_path=None, **kw):
    lc = Counting(size=16, docs_calls=[])
    cache = QueryCache(str(tmp_path / "q.sqlite")) if tmp_path else None
    return LangChainEmbedder(lc, "fake/m", sparse=Sparse(), cache=cache, **kw), lc


def test_batches_and_dim():
    e, lc = emb(batch=4)
    assert len(e.dense([f"t{i}" for i in range(10)])) == 10
    assert lc.docs_calls == [4, 4, 2]
    assert e.dim == 16 and lc.query_calls == 1          # measured once by one probe
    assert e.dim == 16 and lc.query_calls == 1


def test_dim_from_config_makes_no_call():
    e, lc = emb(dim=16)
    assert e.dim == 16 and lc.query_calls == 0


def test_retries_429_and_5xx_not_4xx():
    class Err(Exception):
        def __init__(self, code):
            self.status_code = code

    fails = [Err(429), Err(503)]

    class Flaky(DeterministicFakeEmbedding):
        def embed_query(self, text):
            if fails:
                raise fails.pop(0)
            return super().embed_query(text)

    slept = []
    e = LangChainEmbedder(Flaky(size=8), "m", sparse=Sparse(), sleep=slept.append)
    assert len(e.dense_query("q")) == 8 and slept == [1.0, 2.0]
    fails.append(Err(401))
    with pytest.raises(Err):
        e.dense_query("q2")


def test_query_cache_second_run_makes_no_call(tmp_path):
    e, lc = emb(tmp_path)
    v = e.dense_query("who wrote it")
    e2, lc2 = emb(tmp_path)                              # a new process: same file, fresh embedder
    assert e2.dense_query("who wrote it") == pytest.approx(v) and lc2.query_calls == 0


def test_make_embedder_kinds(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")    # constructing the client makes no request
    assert isinstance(make_embedder("fake"), FakeEmbedder)
    e = make_embedder(env={"FOLIO_EMB_CACHE": str(tmp_path), "EMBEDDINGS_DIM": "256"})
    assert isinstance(e, LangChainEmbedder) and e.model == "openai/text-embedding-3-small" and e.dim == 256
    assert e.lc.dimensions == 256
    with pytest.raises(ValueError):
        make_embedder(env={"FOLIO_EMBEDDINGS": "nope"})


def test_collection_of_another_model_fails_loudly():
    cl = make_client()
    ch = [Chunk(book_id=1, chapter_idx=0, chunk_idx=0, start_char=0, end_char=5, text="a b c")]
    a = FakeEmbedder(dim=16)
    index_chunks(cl, a, ch)
    assert cl.scroll("chunks", limit=1)[0][0].payload["emb_model"] == model_name(a) == "fake"
    with pytest.raises(ValueError, match="16-d"):
        ensure_collection(cl, 32)
    with pytest.raises(ValueError, match="embedded with fake"):
        ensure_collection(cl, 16, model="openai/x")
