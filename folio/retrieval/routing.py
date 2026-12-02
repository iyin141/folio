"""Stage 1: the Qdrant `books` collection (one dense vector from a synopsis + a sparse vector over title, author and
synopsis; payload = the Book fields + synopsis + is_benchmark) and the BookRouter (hybrid search over `books`, rank-fused
with a vote from the top passage hits).

Synopsis source, pluggable: a JSONL file {"id": 123, "synopsis": "..."} made offline by a small local model on a GPU
(folio.retrieval.synopsis, Claude Haiku), else the no-LLM fallback: title + author + subjects + the opening ~200 tokens.

    python -m folio.retrieval.routing INGEST_DIR [--synopses synopses.jsonl] [--benchmark-ids ids.txt] [--qdrant-url URL]
"""
from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path

from folio.contracts import Book, BookHit, Hit
from folio.ingest.embed import Embedder, model_name
from folio.ingest.index import DENSE, SPARSE, check_collection
from folio.ingest.text import TOKEN_RE
from folio.uploads.scope import owner_filter, visible

BOOKS = "books"
BOOKS_NOLLM = "books_nollm"   # ablation index: books without LLM synopses
RRF_K = 60
OPENING_TOKENS = 200


def load_synopses(path) -> dict[int, str]:
    out: dict[int, str] = {}
    for line in Path(path).read_text("utf-8").splitlines():
        if line.strip():
            d = json.loads(line)
            out[int(d["id"])] = d["synopsis"]
    return out


def fallback_synopsis(book: Book, text: str | None, n_tokens: int = OPENING_TOKENS) -> str:
    """No-LLM synopsis: title, author, subjects, then the first n_tokens tokens of the (cleaned) text."""
    end = 0
    for i, m in enumerate(TOKEN_RE.finditer(text or "")):
        end = m.end()
        if i + 1 >= n_tokens:
            break
    head = [book.title, book.author or "", "; ".join(book.subjects)]
    return ". ".join(p for p in head if p) + ". " + (text or "")[:end].strip()


def make_synopsis(book: Book, text: str | None, synopses: dict[int, str] | None = None) -> str:
    return (synopses or {}).get(book.id) or fallback_synopsis(book, text)


def ensure_books_collection(client, dim: int = 384, name: str = BOOKS, model: str | None = None) -> None:
    from qdrant_client import models as m
    check_collection(client, name, dim, model)
    if not client.collection_exists(name):
        client.create_collection(
            name, vectors_config={DENSE: m.VectorParams(size=dim, distance=m.Distance.COSINE)},
            sparse_vectors_config={SPARSE: m.SparseVectorParams(modifier=m.Modifier.IDF)})
        client.create_payload_index(name, "owner", m.PayloadSchemaType.KEYWORD, wait=False)   # builds in the background; waiting times out on a big collection


def index_books(client, emb: Embedder, items: Iterable[tuple[Book, str]], benchmark_ids: frozenset[int] = frozenset(),
                name: str = BOOKS, batch: int = 32, kinds: dict[int, str] | None = None,
                owner: str | None = None) -> int:
    """items = (Book, synopsis). Point id = Book.id (= Gutenberg id), so re-indexing overwrites. Payload `benchmark` =
    "narrativeqa" | "quality" | "none" (from `kinds`; an id only in `benchmark_ids` counts as "narrativeqa")."""
    from qdrant_client import models as m
    ensure_books_collection(client, emb.dim, name, model_name(emb))
    items, n = list(items), 0
    for i in range(0, len(items), batch):
        part = items[i:i + batch]
        dense = emb.dense([s for _, s in part])
        sparse = emb.sparse([f"{b.title} {b.author or ''} {s}" for b, s in part])
        client.upsert(name, points=[
            m.PointStruct(id=b.id, payload={**b.model_dump(), "synopsis": s, "emb_model": model_name(emb), "is_benchmark": b.id in benchmark_ids or b.id in (kinds or {}),
                                        "benchmark": (kinds or {}).get(b.id) or ("narrativeqa" if b.id in benchmark_ids else "none"),
                                        **({"owner": owner} if owner else {})},
                          vector={DENSE: d, SPARSE: m.SparseVector(indices=sp[0], values=sp[1])})
            for (b, s), d, sp in zip(part, dense, sparse)], wait=True)
        n += len(part)
    return n


def book_from_payload(p: dict, fallback_id: int | None = None) -> Book:
    if not p:
        return Book(id=fallback_id, gutenberg_id=fallback_id, title=f"Book {fallback_id}")
    return Book(**{k: v for k, v in p.items() if k in Book.model_fields})


def vote_scores(hits: Iterable[Hit]) -> dict[int, float]:
    """Per-book score aggregation over ranked passage hits: sum of 1/(RRF_K + rank). Many good passages beat one."""
    agg: dict[int, float] = defaultdict(float)
    for rank, h in enumerate(hits):
        agg[h.chunk.book_id] += 1.0 / (RRF_K + rank + 1)
    return agg


class BookRouter:
    def __init__(self, client, emb: Embedder, books: str = BOOKS, vote_weight: float = 1.0):
        self.client, self.emb, self.books, self.vote_weight = client, emb, books, vote_weight

    def fetch_books(self, ids: list[int], owner: str | None = None) -> dict[int, Book]:
        """Books by id. An upload the caller may not see is left out of the result (never a fallback stub)."""
        pts = self.client.retrieve(self.books, ids, with_payload=True) if ids and self.client.collection_exists(self.books) else []
        hidden = {p.id for p in pts if not visible((p.payload or {}).get("owner"), owner)}
        got = {p.id: book_from_payload(p.payload) for p in pts}
        return {i: got.get(i) or book_from_payload({}, i) for i in ids if i not in hidden}

    def _search_books(self, question: str, pool: int, owner: str | None = None) -> list[int]:
        from qdrant_client import models as m
        if not self.client.collection_exists(self.books):
            return []
        dq = self.emb.dense_query(question)
        i, v = self.emb.sparse_query(question)
        flt = owner_filter(owner)
        pts = self.client.query_points(
            self.books, limit=pool, query=m.FusionQuery(fusion=m.Fusion.RRF), with_payload=False, prefetch=[
                m.Prefetch(query=dq, using=DENSE, limit=pool, filter=flt),
                m.Prefetch(query=m.SparseVector(indices=i, values=v), using=SPARSE, limit=pool, filter=flt)]).points
        return [p.id for p in pts]

    def route(self, question: str, top_b: int, passage_hits: Iterable[Hit] = (), use_books: bool = True,
              owner: str | None = None) -> list[BookHit]:
        """Top-B books by rank fusion of (a) hybrid search over `books` and (b) the vote of the passage hits.
        use_books=False ranks by the vote alone (how passage-only methods get a routing score)."""
        scores: dict[int, float] = defaultdict(float)
        if use_books:
            for r, bid in enumerate(self._search_books(question, max(top_b * 4, 20), owner)):
                scores[bid] += 1.0 / (RRF_K + r + 1)
        for r, (bid, _) in enumerate(sorted(vote_scores(passage_hits).items(), key=lambda kv: -kv[1])):
            scores[bid] += self.vote_weight / (RRF_K + r + 1)
        top = sorted(scores, key=lambda b: -scores[b])[:top_b]
        books = self.fetch_books(top, owner)
        return [BookHit(book=books[b], score=scores[b]) for b in top if b in books]


def build_books_index(repo, client, emb: Embedder, synopses_path=None, benchmark_ids: frozenset[int] = frozenset(),
                      name: str = BOOKS, kinds: dict[int, str] | None = None) -> int:
    synopses = load_synopses(synopses_path) if synopses_path else None
    n, off = 0, 0
    while True:
        books, total = repo.list(off, 200)
        if not books:
            return n
        n += index_books(client, emb, [(b, make_synopsis(b, repo.text(b.id), synopses)) for b in books], benchmark_ids,
                       name, kinds=kinds)
        off += len(books)


if __name__ == "__main__":
    import argparse
    import os
    from folio.ingest.embed import make_embedder
    from folio.ingest.index import make_client
    from folio.ingest.deps import make_repo
    from folio.ingest.gutenberg import benchmark_kinds_from_eval_cache
    ap = argparse.ArgumentParser()
    ap.add_argument("ingest_dir")
    ap.add_argument("--synopses")
    ap.add_argument("--benchmark-ids", help="file with one Gutenberg id per line")
    ap.add_argument("--eval-cache", help="data/eval dir: marks which benchmark (narrativeqa | quality) each book is in")
    ap.add_argument("--collection", default=BOOKS, help="books collection name (e.g. books_nollm for the no-LLM ablation)")
    ap.add_argument("--qdrant-url")
    a = ap.parse_args()
    kinds = benchmark_kinds_from_eval_cache(a.eval_cache) if a.eval_cache else None
    ids = frozenset(int(x) for x in Path(a.benchmark_ids).read_text().split()) if a.benchmark_ids else frozenset()
    cl = make_client(url=a.qdrant_url, path=None if a.qdrant_url else f"{a.ingest_dir}/qdrant")
    print(build_books_index(make_repo(a.ingest_dir), cl, make_embedder(cache_dir=os.getenv("FOLIO_MODEL_CACHE"), local_files_only=os.getenv("HF_HUB_OFFLINE") == "1"), a.synopses, ids, a.collection, kinds), "books indexed in", a.collection)
