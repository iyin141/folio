import pytest

from folio.contracts import BUDGET_TOKENS, Hit, MethodConfig
from folio.eval.registry import METHODS, get_retriever
from folio.ingest.embed import FakeEmbedder
from folio.ingest.index import index_chunks, make_client
from folio.ingest.text import count_tokens
from folio.reader.graph import build_evidence
from folio.retrieval.pipeline import TwoStageRetriever, register_methods, trim_to_budget
from folio.retrieval.raptor import FakeSummarizer, MemoryTreeStore, build_tree
from folio.retrieval.rerank import FakeReranker
from folio.retrieval.routing import BookRouter

from .conftest import corpus, mk_chunks

Q = "where did the captain hide the silver compass"


def test_two_stage_beats_passage_only_on_distractor(retr):
    flat = retr.retrieve(Q, MethodConfig(name="hybrid", top_k=5))
    two = retr.retrieve(Q, MethodConfig(name="two-stage", two_stage=True, route_top_b=1, top_k=5))
    assert flat.hits[0].chunk.book_id == 20                       # the planted distractor wins a flat search
    assert [b.book.id for b in two.routed_books] == [10]          # routing sees through it
    assert two.hits and {h.chunk.book_id for h in two.hits} == {10}


def test_filter_on_routed_books_restricts_hits(retr):
    r = retr.retrieve("roses and soil in spring garden", MethodConfig(name="t", two_stage=True, route_top_b=2, top_k=30))
    routed = {b.book.id for b in r.routed_books}
    assert len(routed) == 2 and 30 in routed
    assert {h.chunk.book_id for h in r.hits} <= routed
    r1 = retr.retrieve(Q, MethodConfig(name="t", top_k=30), book_id=30)    # explicit book: nothing else leaks in
    assert {h.chunk.book_id for h in r1.hits} == {30}


def test_routing_accuracy_on_synthetic_library(client, emb):
    router = BookRouter(client, emb)
    cases = [("sailors in a storm near the harbour", 10), ("bread flour and butter in the oven", 20),
             ("watering roses with soil", 30), ("a camel caravan crossing the dunes", 40),
             ("pie baking sugar", 20), ("ship anchor waves", 10)]
    hits1 = sum(router.route(q, 1)[0].book.id == g for q, g in cases)
    hits3 = sum(g in [b.book.id for b in router.route(q, 3)] for q, g in cases)
    assert hits1 == len(cases) and hits3 == len(cases)
    top = router.route("camel dunes", 1)[0].book
    assert (top.title, top.author, top.subjects) == ("Desert Travels", "D. Walker", ["travel"])


def test_passage_only_still_reports_voted_books(retr):
    r = retr.retrieve("roses and soil in spring garden", MethodConfig(name="bm25", dense=False, fusion="none"))
    assert r.routed_books[0].book.id == 30 and len(r.routed_books) <= 5


def test_dos_order_is_reading_order_of_the_same_passages(retr):
    base = MethodConfig(name="two-stage", two_stage=True, route_top_b=2, top_k=12)
    plain = retr.retrieve("captain ship voyage sea", base)
    dos = retr.retrieve("captain ship voyage sea", base.model_copy(update={"dos_order": True}))
    key = [(h.chunk.book_id, h.chunk.start_char) for h in dos.hits]
    assert key == sorted(key)
    assert {(h.chunk.book_id, h.chunk.chunk_idx) for h in plain.hits} == {(h.chunk.book_id, h.chunk.chunk_idx) for h in dos.hits}
    assert [h.chunk.chunk_idx for h in plain.hits] != [h.chunk.chunk_idx for h in dos.hits]


@pytest.fixture
def big_client():
    """One 100-token-chunk library: any method fills a budget with the same number of passages."""
    emb, cl = FakeEmbedder(), make_client()
    chunks = []
    for b in (1, 2):
        chunks += mk_chunks(b, [f"captain ship sea voyage item{b}n{i}" for i in range(120)], size=100)
    index_chunks(cl, emb, chunks)
    return cl, emb


def test_equal_budget_trim_is_identical_across_methods(big_client):
    cl, emb = big_client
    retr = TwoStageRetriever(cl, emb, FakeReranker())
    counts = {}
    for budget in ("2k", "4k", "8k"):
        sizes = set()
        for name, cfg in METHODS.items():
            r = retr.retrieve("captain ship sea voyage", cfg.model_copy(update={"budget": budget}), 1 if cfg.oracle_book else None)
            used = sum(count_tokens(h.chunk.text) for h in r.hits)
            assert used <= BUDGET_TOKENS[budget], name
            sizes.add(len(r.hits))
        assert len(sizes) == 1, (budget, sizes)                     # every method keeps the same number of passages
        counts[budget] = sizes.pop()
    assert counts["2k"] < counts["4k"] < counts["8k"]


def test_trim_to_budget_rule():
    def mk(i, n):
        return Hit(chunk=mk_chunks(1, [" ".join(["w"] * n)])[0].model_copy(update={"chunk_idx": i}), score=1)

    hits = [mk(0, 60), mk(1, 30), mk(2, 20), mk(3, 5)]
    assert [h.chunk.chunk_idx for h in trim_to_budget(hits, 100)] == [0, 1]    # stops at the first overflow
    assert [h.chunk.chunk_idx for h in trim_to_budget(hits, 10)] == [0]        # top hit always kept


def test_oracle_book(retr):
    r = retr.retrieve(Q, METHODS["oracle-book"], book_id=10)
    assert [b.book.id for b in r.routed_books] == [10] and {h.chunk.book_id for h in r.hits} == {10}
    assert retr.retrieve(Q, METHODS["oracle-book"]).hits            # no gold id (movie row): degrades, no crash


def test_every_method_config_resolves_and_registers(retr, emb, client):
    store = MemoryTreeStore()
    store.save(build_tree(10, [c for c in corpus() if c.book_id == 10], emb, FakeSummarizer(), cluster_size=3))
    retr.trees = store
    register_methods(retr)
    assert len(METHODS) == 8
    for name, cfg in METHODS.items():
        r = get_retriever(name, []).retrieve(Q, cfg, 10 if cfg.oracle_book else None)
        assert r.hits and r.routed_books, name
        assert all(k != "total" for k in r.timings_ms) and all(v >= 0 for v in r.timings_ms.values())
        assert ("rerank" in r.timings_ms) == cfg.rerank, name
        assert ("route" in r.timings_ms) == cfg.two_stage, name
        assert (r.hits[0].rerank is not None) == cfg.rerank, name


def test_multi_hit_scores_distinct_and_evidence_ids_count(retr):
    r = retr.retrieve("captain ship voyage sea", MethodConfig(name="h", rerank=True, top_k=8))
    assert len(r.hits) >= 5
    assert len({h.score for h in r.hits}) == len(r.hits)
    assert [h.score for h in r.hits] == sorted((h.score for h in r.hits), reverse=True)
    assert [e.id for e in build_evidence(r.hits)] == [f"E{i}" for i in range(1, len(r.hits) + 1)]
    hy = retr.retrieve("captain ship voyage sea", MethodConfig(name="h", top_k=8))
    assert all(h.fused is not None and h.dense is not None and h.bm25 is not None for h in hy.hits[:1])


def test_raptor_collapsed_tree_returns_summary_nodes(retr, emb):
    leaves = [c for c in corpus() if c.book_id == 10]
    store = MemoryTreeStore()
    tree = build_tree(10, leaves, emb, FakeSummarizer(), cluster_size=3)
    assert tree.nodes and tree.nodes[-1].level >= 2 and len({n.idx for n in tree.nodes}) == len(tree.nodes)
    retr.trees = store
    store.save(tree)
    r = retr.retrieve("captain ship voyage sea", METHODS["raptor"].model_copy(update={"rerank": False, "route_top_b": 1}))
    assert any(h.chunk.chapter_idx < 0 for h in r.hits) and any(h.chunk.chapter_idx >= 0 for h in r.hits)
    assert {h.chunk.book_id for h in r.hits} == {10}


def test_budget_key_outside_budget_tokens_means_no_trim(big_client):
    """The eval runner's deep recall call: top_k passages, no token-budget trim (100-token chunks, 2k would keep ~20)."""
    cl, emb = big_client
    retr = TwoStageRetriever(cl, emb, FakeReranker())
    cfg = METHODS["hybrid-rerank"].model_copy(update={"budget": "recall", "top_k": 50})
    assert len(retr.retrieve("captain ship sea voyage", cfg).hits) == 50


def test_nollm_ablation_routes_on_its_own_books_collection(retr, emb, client):
    from folio.contracts import Book
    from folio.eval.registry import ABLATIONS, get_method
    from folio.retrieval.routing import BOOKS_NOLLM, fallback_synopsis, index_books
    from tests.retrieval.conftest import THEMES
    assert "two-stage-nollm" in ABLATIONS and "two-stage-nollm" not in METHODS      # not part of `--method all`
    assert get_method("two-stage-nollm").two_stage
    index_books(client, emb, [(Book(id=b, gutenberg_id=b, title=t[0], author=t[1], subjects=t[2]),
                               fallback_synopsis(Book(id=b, title=t[0], author=t[1], subjects=t[2]), t[3]))
                              for b, t in THEMES.items()], name=BOOKS_NOLLM)
    register_methods(retr)
    nollm = get_retriever("two-stage-nollm", [])
    assert nollm is not retr and nollm.router.books == BOOKS_NOLLM and retr.router.books == "books"
    r = nollm.retrieve(Q, get_method("two-stage-nollm"))
    assert r.routed_books and r.routed_books[0].book.id == 10
