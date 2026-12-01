"""Run the Folio MCP server over stdio: `python -m folio.mcp_server`.

Wires the real retriever (folio.retrieval.factory) and the book text store (folio.ingest.deps.get_repo) into the
tools. Models load on the first search, not at start-up."""
from __future__ import annotations


def _passage(book_id: int, start_char: int, end_char: int) -> str:
    from folio.ingest.deps import get_repo

    text = get_repo().text(book_id)
    if text is None:
        raise ValueError(f"book {book_id} is not in the library")
    if not 0 <= start_char < end_char <= len(text):
        raise ValueError(f"span {start_char}:{end_char} is outside book {book_id} (length {len(text)})")
    return text[start_char:end_char]


class _LazyRetriever:
    """Builds the real retriever on first use, so `tools/list` works without models on disk."""

    def __init__(self):
        self._r = None

    def retrieve(self, question, method, book_id=None, owner=None):
        if self._r is None:
            from folio.retrieval.factory import build_retriever
            self._r = build_retriever()
        return self._r.retrieve(question, method, book_id, owner)


def main() -> None:
    from folio.mcp_server.server import build_server

    build_server(_LazyRetriever(), _passage).run()


if __name__ == "__main__":
    main()
