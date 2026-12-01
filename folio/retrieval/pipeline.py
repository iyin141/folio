"""The retriever for every plan row. One class, every method a MethodConfig:

  passage search (bm25 / dense / hybrid RRF)  ->  [two_stage: route books first, filter the search to them]
  ->  [raptor: merge summary nodes of the routed books]  ->  [rerank]  ->  trim to the token budget  ->  [dos_order]

Equal budgets: the trim is one function (`trim_to_budget`) applied to the final ranked list for every method, and it
picks WHICH passages survive by relevance; DOS ordering then only re-sorts that surviving set into reading order
(sorting first and trimming after would cut the end of the book instead of the least relevant passages).
`top_k` is the minimum retrieval depth; the depth grows with the budget (budget // 100 passages) so 2k/4k/8k differ.

timings_ms holds disjoint stage times (no "total" key: the eval runner sums the values).
Oracle: `oracle_book` needs the gold book as `book_id`; without one it degrades to an unfiltered search.
"""
from __future__ import annotations

import copy

import time

from folio.contracts import BUDGET_TOKENS, BookHit, Chunk, Hit, MethodConfig, RetrievalResult
from folio.ingest.embed import Embedder
from folio.ingest.index import COLLECTION, DENSE, SPARSE
from folio.ingest.text import count_tokens
from folio.uploads.scope import owner_filter

from .raptor import TreeStore, collapsed_search, node_chunk
from .rerank import Reranker
from .routing import BOOKS, BOOKS_NOLLM, RRF_K, BookRouter

VOTE_K = 50          # passages whose vote feeds book routing
RERANK_POOL = 50     # candidates the cross-encoder sees
PASSAGES_PER_BUDGET_TOKEN = 100   # depth = budget // 100 passages


def trim_to_budget(hits: list[Hit], budget_tokens: int) -> list[Hit]:
    """Keep hits in order until the next one would overflow (the top hit is always kept). Same rule for every method."""
    out, used = [], 0
    for h in hits:
        n = count_tokens(h.chunk.text)
        if out and used + n > budget_tokens:
            break
        used += n
        out.append(h)
    return out


def dos_sort(hits: list[Hit]) -> list[Hit]:
    return sorted(hits, key=lambda h: (h.chunk.book_id, h.chunk.start_char))


class TwoStageRetriever:
    def __init__(self, client, emb: Embedder, reranker: Reranker | None = None, router: BookRouter | None = None,
                 trees: TreeStore | None = None, chunks: str = COLLECTION, books: str = BOOKS,
                 vote_k: int = VOTE_K, rerank_pool: int = RERANK_POOL):
        self.client, self.emb, self.reranker, self.trees = client, emb, reranker, trees
        self.router = router or BookRouter(client, emb, books)
        self.chunks, self.vote_k, self.rerank_pool = chunks, vote_k, rerank_pool

    def with_books(self, books: str) -> "TwoStageRetriever":
        """Same retriever routing on another books collection (the no-LLM synopsis ablation)."""
        other = copy.copy(self)
        other.router = BookRouter(self.client, self.emb, books)
        return other

    # -- passage search ---------------------------------------------------------------------------------------
    def _passages(self, dq, sq, method: MethodConfig, book_ids: list[int] | None, k: int,
                  owner: str | None = None) -> list[Hit]:
        from qdrant_client import models as m
        flt = owner_filter(owner, [m.FieldCondition(key="book_id", match=m.MatchAny(any=book_ids))]
                           if book_ids is not None else None)
        pre = max(k * 2, 50)
        scores: dict[int, dict[str, float]] = {}
        payload: dict[int, dict] = {}

        def run(leg, q, using, limit, prefetch=None):
            pts = self.client.query_points(self.chunks, query=q, using=using, prefetch=prefetch, limit=limit,
                                           query_filter=flt, with_payload=True).points
            for p in pts:
                scores.setdefault(p.id, {})[leg] = p.score
                payload[p.id] = p.payload
            return [p.id for p in pts]

        if method.dense and method.sparse and method.fusion == "rrf":
            run("dense", dq, DENSE, pre)
            run("bm25", sq, SPARSE, pre)
            order = run("fused", m.FusionQuery(fusion=m.Fusion.RRF), None, k, prefetch=[
                m.Prefetch(query=dq, using=DENSE, limit=pre, filter=flt),
                m.Prefetch(query=sq, using=SPARSE, limit=pre, filter=flt)])
            main = "fused"
        elif method.sparse and not (method.dense and method.fusion == "none"):
            order, main = run("bm25", sq, SPARSE, k), "bm25"
        else:
            order, main = run("dense", dq, DENSE, k), "dense"
        return [Hit(chunk=Chunk(**payload[i]), score=scores[i][main], bm25=scores[i].get("bm25"),
                    dense=scores[i].get("dense"), fused=scores[i].get("fused")) for i in order]

    def _raptor(self, leaves: list[Hit], dq: list[float], ids: list[int], k: int) -> list[Hit]:
        """Collapsed tree: leaves and summary nodes of the routed books, fused by reciprocal rank."""
        nodes = []
        for b in ids:
            tree = self.trees.load(b) if self.trees else None
            nodes += [(b, n) for n in tree.nodes] if tree else []
        if not nodes:
            return leaves
        sims = collapsed_search([n for _, n in nodes], dq, k)
        owner = {id(n): b for b, n in nodes}
        summ = [Hit(chunk=node_chunk(owner[id(n)], n), score=s, dense=s) for n, s in sims]
        fused: dict[tuple[int, int], tuple[float, Hit]] = {}
        for lst in (leaves, summ):
            for r, h in enumerate(lst):
                key = (h.chunk.book_id, h.chunk.chunk_idx)
                fused[key] = (fused.get(key, (0.0, h))[0] + 1.0 / (RRF_K + r + 1), h)
        return [h.model_copy(update={"score": s}) for s, h in sorted(fused.values(), key=lambda t: -t[0])]

    # -- the retriever ----------------------------------------------------------------------------------------
    def retrieve(self, question: str, method: MethodConfig, book_id: int | None = None,
                 owner: str | None = None) -> RetrievalResult:
        from qdrant_client import models as m
        if not (method.sparse or method.dense):
            raise ValueError("MethodConfig needs sparse or dense enabled")
        T: dict[str, float] = {}
        t = time.perf_counter()

        def lap(stage: str):
            nonlocal t
            now = time.perf_counter()
            T[stage] = (now - t) * 1000
            t = now

        budget = BUDGET_TOKENS.get(method.budget)      # a budget key outside BUDGET_TOKENS = no trim (eval recall depth)
        depth = max(method.top_k, budget // PASSAGES_PER_BUDGET_TOKEN) if budget else method.top_k
        pool = max(depth, self.rerank_pool) if method.rerank and self.reranker else depth
        dq = self.emb.dense_query(question) if (method.dense or method.raptor) else None
        sq = None
        if method.sparse:
            i, v = self.emb.sparse_query(question)
            sq = m.SparseVector(indices=i, values=v)
        lap("embed_query")

        routed: list[BookHit] = []
        ids: list[int] | None = [book_id] if book_id is not None else None
        if ids:
            routed = [BookHit(book=b, score=1.0) for b in self.router.fetch_books(ids, owner).values()]
        elif method.two_stage:
            votes = self._passages(dq, sq, method, None, self.vote_k, owner)
            routed = self.router.route(question, method.route_top_b, votes, owner=owner)
            ids = [b.book.id for b in routed]
            lap("route")
        hits = self._passages(dq, sq, method, ids, pool, owner)
        if ids is None:                                    # passage-only: still report the books the hits vote for
            routed = self.router.route(question, 5, hits, use_books=False, owner=owner)
        lap("passages")
        if method.raptor and ids:
            hits = self._raptor(hits, dq, ids, pool)
            lap("raptor")
        if method.rerank and self.reranker and hits:
            sc = self.reranker.score(question, [h.chunk.text for h in hits])
            hits = sorted((h.model_copy(update={"rerank": s, "score": s}) for h, s in zip(hits, sc)),
                          key=lambda h: -h.score)
            lap("rerank")
        if budget:
            hits = trim_to_budget(hits, budget)
        if method.dos_order:
            hits = dos_sort(hits)
        lap("trim")
        return RetrievalResult(routed_books=routed, hits=hits, timings_ms=T)


def register_methods(retriever) -> None:
    """Wire every plan row (bm25, dense, hybrid, hybrid-rerank, two-stage, two-stage-dos, raptor, oracle-book) into
    B2's eval registry; the same retriever object serves them all, the MethodConfig does the rest."""
    from folio.eval.registry import ABLATIONS, METHODS, register_retriever
    for name in METHODS:
        register_retriever(name, lambda _questions, r=retriever: r)
    for name in ABLATIONS:     # two-stage-nollm routes on BOOKS_NOLLM (`routing --collection books_nollm`)
        register_retriever(name, lambda _questions, r=retriever.with_books(BOOKS_NOLLM): r)
