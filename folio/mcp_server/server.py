"""MCP tools over the Retriever protocol and an injected passage lookup (B1 provides the real one).

`LibraryTools` holds the plain functions (tested directly); `build_server` registers them on a FastMCP server.
The integration wires the real retriever and runs `build_server(...).run()` (stdio)."""
from __future__ import annotations

from collections.abc import Callable

from folio.contracts import BUDGET_TOKENS, MethodConfig, Retriever

PassageLookup = Callable[[int, int, int], str]  # (book_id, start_char, end_char) -> text


class LibraryTools:
    def __init__(self, retriever: Retriever, passage: PassageLookup):
        self.retriever, self.passage = retriever, passage

    def search_library(self, query: str, budget: str = "4k", book_id: int | None = None, top_k: int = 10) -> list[dict]:
        """Search passages across the library (or inside one book). Returns passages with their scores."""
        if budget not in BUDGET_TOKENS:
            raise ValueError(f"budget must be one of {sorted(BUDGET_TOKENS)}")
        res = self.retriever.retrieve(query, MethodConfig(name="mcp-search", budget=budget, top_k=top_k, rerank=True), book_id)
        return [{"book_id": h.chunk.book_id, "chapter_idx": h.chunk.chapter_idx, "start_char": h.chunk.start_char,
                 "end_char": h.chunk.end_char, "score": h.rerank if h.rerank is not None else h.score,
                 "text": h.chunk.text} for h in res.hits[:top_k]]

    def route_books(self, query: str, top_b: int = 3) -> list[dict]:
        """Which books are most likely to contain the answer. Returns the top books with routing scores."""
        res = self.retriever.retrieve(query, MethodConfig(name="mcp-route", two_stage=True, route_top_b=top_b), None)
        return [{"book_id": b.book.id, "title": b.book.title, "author": b.book.author, "score": b.score}
                for b in res.routed_books[:top_b]]

    def get_passage(self, book_id: int, start_char: int, end_char: int) -> dict:
        """The exact text of a book between two character offsets."""
        if start_char < 0 or end_char <= start_char:
            raise ValueError("need 0 <= start_char < end_char")
        return {"book_id": book_id, "start_char": start_char, "end_char": end_char,
                "text": self.passage(book_id, start_char, end_char)}


def build_server(retriever: Retriever, passage: PassageLookup):
    from mcp.server.fastmcp import FastMCP

    tools, server = LibraryTools(retriever, passage), FastMCP("folio")
    for fn in (tools.search_library, tools.route_books, tools.get_passage):
        server.tool()(fn)
    return server
