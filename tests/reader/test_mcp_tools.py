import asyncio

import pytest

from folio.mcp_server import LibraryTools, build_server

from .conftest import FakeRetriever


def tools():
    return LibraryTools(FakeRetriever(rerank=True), lambda b, s, e: f"book {b} [{s}:{e}]")


def test_search_library():
    t = tools()
    res = t.search_library("q", budget="2k", top_k=2)
    assert len(res) == 2 and res[0]["book_id"] == 11 and res[0]["text"] == "The fox is red." and res[0]["score"] == 0.9
    assert t.retriever.calls[0][1].budget == "2k"
    with pytest.raises(ValueError):
        t.search_library("q", budget="9k")


def test_route_books():
    res = tools().route_books("q", top_b=1)
    assert res == [{"book_id": 11, "title": "Alpha", "author": None, "score": 0.9}]


def test_get_passage():
    assert tools().get_passage(7, 10, 20)["text"] == "book 7 [10:20]"
    with pytest.raises(ValueError):
        tools().get_passage(7, 20, 10)


def test_server_registers_three_tools():
    server = build_server(FakeRetriever(), lambda b, s, e: "x")
    names = {t.name for t in asyncio.run(server.list_tools())}
    assert names == {"search_library", "route_books", "get_passage"}
