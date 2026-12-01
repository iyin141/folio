"""Passage-only retriever over the Qdrant `chunks` collection: BM25, dense, or hybrid (server-side RRF).
Implements contracts.Retriever. Which legs run comes from MethodConfig (sparse / dense / fusion / top_k / budget)."""
from __future__ import annotations

import time

from folio.contracts import BUDGET_TOKENS, Chunk, Hit, MethodConfig, RetrievalResult

from folio.uploads.scope import owner_filter

from .embed import Embedder
from .index import COLLECTION, DENSE, SPARSE
from .text import count_tokens

PREFETCH_MIN = 50


class QdrantRetriever:
    def __init__(self, client, embedder: Embedder, collection: str = COLLECTION):
        self.client, self.emb, self.collection = client, embedder, collection

    def _query(self, q, using, limit, flt, prefetch=None):
        return self.client.query_points(self.collection, query=q, using=using, prefetch=prefetch, limit=limit,
                                        query_filter=flt, with_payload=True).points

    def retrieve(self, question: str, method: MethodConfig, book_id: int | None = None,
                 owner: str | None = None) -> RetrievalResult:
        from qdrant_client import models as m
        if not (method.sparse or method.dense):
            raise ValueError("MethodConfig needs sparse or dense enabled")
        flt = owner_filter(owner, [m.FieldCondition(key="book_id", match=m.MatchValue(value=book_id))]
                           if book_id is not None else None)
        k, pre = method.top_k, max(method.top_k * 4, PREFETCH_MIN)
        t0 = time.perf_counter()
        T: dict[str, float] = {}
        scores: dict[int, dict[str, float]] = {}
        payload: dict[int, dict] = {}

        def run(leg: str, q, using, limit, **kw):
            t = time.perf_counter()
            pts = self._query(q, using, limit, flt, **kw)
            T[leg] = (time.perf_counter() - t) * 1000
            for p in pts:
                scores.setdefault(p.id, {})[leg] = p.score
                payload[p.id] = p.payload
            return [p.id for p in pts]

        dq = sq = None
        if method.dense:
            dq = self.emb.dense_query(question)
        if method.sparse:
            i, v = self.emb.sparse_query(question)
            sq = m.SparseVector(indices=i, values=v)
        T["embed_query"] = (time.perf_counter() - t0) * 1000
        order: list[int] = []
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

        hits, used = [], 0
        budget = BUDGET_TOKENS.get(method.budget)   # unknown key = no trim (eval recall depth)
        for pid in order[:k]:
            ch = Chunk(**payload[pid])
            n = count_tokens(ch.text)
            if budget and hits and used + n > budget:                   # trim to the budget (the top hit is always kept)
                break
            used += n
            s = scores[pid]
            hits.append(Hit(chunk=ch, score=s[main], bm25=s.get("bm25"), dense=s.get("dense"), fused=s.get("fused")))
        T["total"] = (time.perf_counter() - t0) * 1000
        return RetrievalResult(hits=hits, timings_ms=T)


def register_with_eval(client, embedder: Embedder) -> None:
    """Wire the bm25 / dense / hybrid method names into B2's eval registry (the factory ignores the questions)."""
    from folio.eval.registry import register_retriever
    r = QdrantRetriever(client, embedder)
    for name in ("bm25", "dense", "hybrid"):
        register_retriever(name, lambda _questions, r=r: r)
