import pytest

from folio.contracts import Book

from folio.ingest.repo import BookRecord, JsonRepo
from folio.mcp_server import __main__ as mcp_main


def test_passage_reads_book_text_and_rejects_bad_spans(tmp_path, monkeypatch):
    repo = JsonRepo(tmp_path)
    text = "It was a dark and stormy night."
    repo.save(BookRecord(book=Book(id=7, title="T"), sha256="x", status="indexed"), text)
    monkeypatch.setattr("folio.ingest.deps.get_repo", lambda: repo)
    assert mcp_main._passage(7, 0, 6) == "It was"
    with pytest.raises(ValueError):
        mcp_main._passage(7, 5, 999)
    with pytest.raises(ValueError):
        mcp_main._passage(8, 0, 1)
