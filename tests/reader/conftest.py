import pytest

from folio.contracts import Book, BookHit, Chunk, Hit, MethodConfig, RetrievalResult


def hit(book_id, i, text, **kw):
    chunk = Chunk(book_id=book_id, chapter_idx=0, chunk_idx=i, start_char=i * 100, end_char=i * 100 + len(text), text=text)
    return Hit(chunk=chunk, score=1 - i / 10, **kw)


class FakeRetriever:
    """Several hits across two routed books; records the MethodConfig it was called with."""

    def __init__(self, rerank=False):
        self.rerank, self.calls = rerank, []

    def retrieve(self, question, method: MethodConfig, book_id=None, owner=None):
        self.calls.append((question, method, book_id))
        kw = {"rerank": 0.9} if self.rerank else {}
        return RetrievalResult(
            routed_books=[BookHit(book=Book(id=11, title="Alpha"), score=0.9), BookHit(book=Book(id=22, title="Beta"), score=0.5)],
            hits=[hit(11, 0, "The fox is red.", **kw), hit(11, 1, "The dog is blue.", **kw), hit(22, 5, "The cat is green.", **kw)],
            timings_ms={"retrieve": 1.0})


@pytest.fixture
def retriever():
    return FakeRetriever()
