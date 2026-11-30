import shutil
from pathlib import Path

import httpx
import pytest

from folio.eval import cli, registry
from folio.eval.store_pg import DbRunStore
from folio.ingest import gutenberg as g

FX = Path(__file__).parents[1] / "eval" / "fixtures"


@pytest.fixture
def data(tmp_path):
    d = tmp_path / "data"
    d.mkdir()
    shutil.copy(FX / "narrativeqa_test_sample.jsonl", d / "narrativeqa_test.jsonl")
    return d


@pytest.fixture(autouse=True)
def _registry_restored():
    r, rd = dict(registry.RETRIEVERS), dict(registry.READERS)
    yield
    registry.RETRIEVERS.clear(), registry.READERS.clear()
    registry.RETRIEVERS.update(r), registry.READERS.update(rd)


def test_dry_run_loads_nothing(data, capsys, monkeypatch):
    def boom(*_):
        raise AssertionError("dry run must not wire retrievers")
    monkeypatch.setattr(cli, "wire_real", boom)
    assert cli.main(["--method", "two-stage,hybrid", "--dataset", "narrativeqa,quality", "--budget", "all", "--reader",
                     "--reader-name", "claude", "--limit", "3", "--data-dir", str(data), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "12 runs (2 methods x 2 datasets x 3 budgets)" in out
    assert "questions=" in out and "reader_calls=0" in out and "expected reader calls:" in out


def test_dry_run_reader_cap(tmp_path, capsys):
    cli.main(["--method", "hybrid", "--dataset", "quality", "--budget", "all", "--reader", "--data-dir", str(tmp_path), "--dry-run"])
    assert "expected reader calls: 200" in capsys.readouterr().out      # only the 4k run uses the reader, capped
    cli.main(["--method", "all", "--dataset", "quality", "--budget", "4k", "--reader-cap", "50", "--reader",
              "--data-dir", str(tmp_path), "--dry-run"])
    assert "expected reader calls: 400" in capsys.readouterr().out      # 8 methods x 50


def test_real_wiring_and_db_store(data, db_url, monkeypatch):
    called = []
    monkeypatch.setattr(cli, "wire_real", lambda kind: (called.append(kind),
                        registry.register_retriever("default", registry.RETRIEVERS["fake-oracle"])))
    assert cli.main(["--method", "hybrid", "--dataset", "narrativeqa", "--budget", "4k", "--limit", "3", "--reader",
                     "--resamples", "10", "--data-dir", str(data)]) == 0
    assert called == ["twostage"]
    from folio.eval.store_pg import default_store
    store = default_store()
    assert isinstance(store, DbRunStore) and [r.method for r in store.list_runs()] == ["hybrid"]
    # fake methods never trigger the real wiring
    called.clear()
    assert cli.main(["--method", "fake-oracle", "--dataset", "narrativeqa", "--limit", "2", "--resamples", "10",
                     "--data-dir", str(data)]) == 0 and called == []


def test_claude_reader_resolves_lazily(monkeypatch):
    registry.READERS.pop("claude", None)
    import folio.reader                       # noqa: F401  (registers on import; here it is a no-op after the first import)
    folio.reader.register_readers()
    assert registry.get_reader("claude").__class__.__name__ == "ClaudeReader"


def test_fetch_downloads_paginates():
    pages = {"https://x/b?l=en": {"results": [{"id": 5, "download_count": 50}, {"id": 2, "download_count": 20}],
                                  "next": "https://x/b?page=2"},
             "https://x/b?page=2": {"results": [{"id": 9, "download_count": None}, {"id": 1, "download_count": 1}],
                                    "next": None}}
    hits = []

    def handler(req):
        hits.append(str(req.url))
        return httpx.Response(200, json=pages[str(req.url)])
    c = httpx.Client(transport=httpx.MockTransport(handler))
    d = g.fetch_downloads(3, c, "https://x/b?l=en", sleep=lambda s: None)
    assert d == {5: 50, 2: 20, 9: 0} and len(hits) == 2
