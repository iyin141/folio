"""A tiny synthetic library with known gold, indexed in an in-memory Qdrant with the hashing FakeEmbedder."""
import pytest

from folio.contracts import Book, Chunk
from folio.ingest.embed import FakeEmbedder
from folio.ingest.index import index_chunks, make_client
from folio.retrieval.pipeline import TwoStageRetriever
from folio.retrieval.rerank import FakeReranker
from folio.retrieval.routing import fallback_synopsis, index_books

THEMES = {
    10: ("The Captain's Voyage", "A. Mariner", ["sea stories"],
         "captain ship voyage sea waves sailors harbour storm anchor silver compass hidden below deck"),
    20: ("Kitchen Recipes", "B. Cook", ["cooking"],
         "recipes kitchen bread butter flour oven sugar soup pie baking"),
    30: ("Garden Secrets", "C. Gardener", ["gardening"],
         "garden roses soil seeds watering spring flowers gardener hedge greenhouse"),
    40: ("Desert Travels", "D. Walker", ["travel"],
         "desert camel sand caravan oasis dunes nomads heat journey stars"),
}


def mk_chunks(book_id, sentences, size=0):
    """sentences -> chunks with contiguous char ranges; `size` pads each chunk to that many tokens (words)."""
    out, pos = [], 0
    for i, s in enumerate(sentences):
        if size:
            s = (s + " " + " ".join(f"pad{book_id}x{i}x{j}" for j in range(size)))[:]
            s = " ".join(s.split()[:size])
        out.append(Chunk(book_id=book_id, chapter_idx=0, chunk_idx=i, start_char=pos, end_char=pos + len(s), text=s))
        pos += len(s) + 1
    return out


def corpus():
    words = {b: t[3].split() for b, t in THEMES.items()}
    chunks = []
    for b, w in words.items():
        sents = [" ".join(w[i:i + 4]) + f" scene {i}" for i in range(0, len(w) - 3, 2)]
        chunks += mk_chunks(b, sents)
    # a passage-level distractor: lives in the cooking book but repeats the gold question word for word
    chunks += mk_chunks(20, ["where did the captain hide the silver compass"])
    for c in chunks[-1:]:
        c.chunk_idx = 500
    return chunks


@pytest.fixture
def emb():
    return FakeEmbedder()


@pytest.fixture
def client(emb):
    cl = make_client()
    index_chunks(cl, emb, corpus())
    index_books(cl, emb, [(Book(id=b, gutenberg_id=b, title=t[0], author=t[1], subjects=t[2]), t[3])
                          for b, t in THEMES.items()], benchmark_ids=frozenset({10}))
    return cl


@pytest.fixture
def retr(client, emb):
    return TwoStageRetriever(client, emb, FakeReranker())


@pytest.fixture
def fallback():
    return fallback_synopsis
