import json
import subprocess
import sys

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from folio.api.routers import galaxy as galaxy_router
from folio.contracts import Book
from folio.ingest.embed import FakeEmbedder
from folio.reader.claude_headless import FakeRunner
from folio.retrieval import factory
from folio.retrieval.galaxy_build import build_galaxy, project
from folio.retrieval.raptor import (CapExceeded, ClaudeSummarizer, FakeSummarizer, JsonTreeStore, build_tree,
                                    estimate_cost)
from folio.retrieval.rerank import FakeReranker, resolve_reranker
from folio.retrieval.routing import fallback_synopsis, load_synopses, make_synopsis

from .conftest import THEMES, corpus


def test_fallback_synopsis_and_file_source(tmp_path):
    b = Book(id=1, title="T", author="A", subjects=["s1", "s2"])
    text = " ".join(f"word{i}" for i in range(1000))
    s = fallback_synopsis(b, text)
    assert s.startswith("T. A. s1; s2. word0 ") and "word199" in s and "word200" not in s
    p = tmp_path / "syn.jsonl"
    p.write_text(json.dumps({"id": 1, "synopsis": "generated"}) + "\n", encoding="utf-8")
    assert make_synopsis(b, text, load_synopses(p)) == "generated"
    assert make_synopsis(Book(id=2, title="Z"), text, load_synopses(p)).startswith("Z. word0")


def test_reranker_fake_and_resolve():
    sc = FakeReranker().score("red fox", ["a red fox", "a blue bird", "red"])
    assert sc[0] > sc[2] > sc[1] and len(set(sc)) == 3
    assert isinstance(resolve_reranker("fake"), FakeReranker)
    assert resolve_reranker("minilm", "m").dir.as_posix().endswith("m/minilm")      # lazy: no file touched


def test_raptor_cost_estimate_and_cap(tmp_path):
    e = estimate_cost([80, 8], cluster_size=8, max_levels=3, usd_per_mtok_in=1.0, usd_per_mtok_out=5.0)
    assert e["calls"] == (10 + 2 + 1) + 1 and e["tokens_in"] == 80 * 400 + 10 * 150 + 2 * 150 + 8 * 400
    assert "usd_equiv" in e and "usd_equiv" not in estimate_cost([8])
    s = ClaudeSummarizer(max_calls=1, runner=FakeRunner(outputs=[{"summary": "one"}, {"summary": "two"}]))
    assert s.summarize(["a", "b"]) == "one"
    with pytest.raises(CapExceeded):
        s.summarize(["c"])
    tree = build_tree(10, [c for c in corpus() if c.book_id == 10], FakeEmbedder(), FakeSummarizer(), cluster_size=3)
    store = JsonTreeStore(tmp_path)
    store.save(tree)
    assert store.load(10) == tree and store.load(99) is None


def test_galaxy_build_and_endpoint(client, tmp_path):
    gal = build_galaxy(client, reducer="pca")
    rows = gal["points"]
    assert [r["id"] for r in rows] == sorted(THEMES) and all(isinstance(r["x"], float) for r in rows)
    assert {r["id"]: r["b"] for r in rows} == {10: 1, 20: 0, 30: 0, 40: 0}
    assert rows[0]["t"] == "The Captain's Voyage" and gal["subjects"][rows[0]["s"]] == "sea stories"
    assert len(project([[1.0, 0, 0], [0, 1.0, 0], [0, 0, 1.0], [1, 1, 1.0]], "pca")) == 4
    f = tmp_path / "galaxy.json"
    app = FastAPI()
    app.include_router(galaxy_router.router)
    app.dependency_overrides[galaxy_router.galaxy_path] = lambda: f
    c = TestClient(app)
    assert c.get("/galaxy").json() == {"subjects": [], "points": []}
    f.write_text(json.dumps(gal), encoding="utf-8")
    got = c.get("/galaxy").json()
    assert len(got["points"]) == 4 and set(got["points"][0]) == {"id", "x", "y", "s", "b", "t", "a"} and got["subjects"] == gal["subjects"]


def test_factory_builds_lazily_and_caches(tmp_path):
    s = factory.RetrievalSettings(ingest_dir=str(tmp_path), rerank_model="fake")
    r = factory.build_retriever(s)
    assert factory.build_retriever(s) is r and hasattr(r, "retrieve")
    env = factory.RetrievalSettings.from_env({"QDRANT_URL": "http://q:6333", "HF_HUB_OFFLINE": "1", "FOLIO_RERANK_MODEL": "bge-m3"})
    assert (env.qdrant_url, env.offline, env.rerank_model) == ("http://q:6333", True, "bge-m3")


def test_importing_the_api_loads_no_heavy_modules():
    code = ("import sys, folio.api.app, folio.retrieval.factory, folio.retrieval.pipeline, folio.retrieval.galaxy_build;"
            "print([m for m in ('torch','umap','sklearn','onnxruntime','sentence_transformers') if m in sys.modules])")
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "[]"


def test_benchmark_kind_in_books_payload_and_galaxy_b(emb, tmp_path):
    import shutil
    from pathlib import Path

    from folio.contracts import Book
    from folio.ingest.gutenberg import benchmark_kinds_from_eval_cache
    from folio.ingest.index import make_client
    from folio.retrieval.routing import index_books
    fx = Path(__file__).parents[1] / "eval" / "fixtures"
    shutil.copy(fx / "narrativeqa_test_sample.jsonl", tmp_path / "narrativeqa_test.jsonl")
    shutil.copy(fx / "quality_dev_sample.jsonl", tmp_path / "quality_dev.jsonl")
    kinds = benchmark_kinds_from_eval_cache(tmp_path)
    assert set(kinds.values()) == {"narrativeqa", "quality"} and len(kinds) == 5   # 2 NarrativeQA + 3 QuALITY books
    nqa, qua = next(g for g, k in kinds.items() if k == "narrativeqa"), next(g for g, k in kinds.items() if k == "quality")
    cl = make_client()
    index_books(cl, emb, [(Book(id=i, title=f"b{i}"), "synopsis") for i in (nqa, qua, 7, 8)],
                benchmark_ids=frozenset({8}), kinds=kinds)               # 8: legacy id list only
    payload = {p.id: p.payload for p in cl.retrieve("books", [nqa, qua, 7, 8], with_payload=True)}
    assert [payload[i]["benchmark"] for i in (nqa, qua, 7, 8)] == ["narrativeqa", "quality", "none", "narrativeqa"]
    assert {r["id"]: r["b"] for r in build_galaxy(cl, reducer="pca")["points"]} == {nqa: 1, qua: 2, 7: 0, 8: 1}
