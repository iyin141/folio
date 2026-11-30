"""PgBookRepo and DbRunStore against the migrated schema: SQLite always, Postgres when TEST_DATABASE_URL is set."""
import pytest

from folio.contracts import Book, Chapter
from folio.db.session import session_factory
from folio.eval.store import JsonFileStore, QResult, RunRecord
from folio.eval.store_pg import DbRunStore, default_store
from folio.ingest import deps
from folio.ingest.repo import BookRecord, JsonRepo
from folio.ingest.repo_pg import PgBookRepo


def _rec(i=7, status="indexed"):
    return BookRecord(book=Book(id=i, gutenberg_id=i, title=f"T{i}", author="A", subjects=["s1", "s2"], n_tokens=9, n_chunks=2),
                      sha256="ab" * 32, status=status, info={"start": 3},
                      chapters=[Chapter(book_id=i, idx=0, title="I", start_char=0, end_char=5),
                                Chapter(book_id=i, idx=1, title=None, start_char=5, end_char=11)])


def _run(rid="r1", created="2026-12-01T10:00:00+00:00"):
    return RunRecord(id=rid, method="hybrid", dataset="narrativeqa", budget="4k", created_at=created, seed=1, limit=5,
                     reader="claude", n_questions=2, n_reader=1, config={"name": "hybrid", "budget": "4k"},
                     metrics={"route@1": {"mean": 0.5, "lo": 0.0, "hi": 1.0, "n": 2}},
                     results=[QResult(qid="a", question="q?", gold_gutenberg_id=7, routing_eligible=True, routed_gids=[7, None],
                                      route_at1=True, route_at5=True, recall=True, answer="x", choice=2, f1=0.5, correct=True,
                                      latency_ms=12.5, tokens_in=3, tokens_out=4, cost_usd_equiv=0.01, evidence_ids=["E1"],
                                      label=None),
                              QResult(qid="b", question="q2", routed_gids=[], label="wrong_book")])


def _check_repo(repo):
    assert repo.get(7) is None and repo.text(7) is None and repo.list() == ([], 0)
    text = "Chapter one.\nbody"
    repo.save(_rec(7), text)
    repo.save(_rec(3, "failed"), "other")
    assert repo.get(7) == _rec(7) and repo.text(7) == text and repo.get(3).status == "failed"
    books, total = repo.list(0, 1)
    assert total == 2 and [b.id for b in books] == [3]
    assert [b.id for b in repo.list(1, 10)[0]] == [7]
    r = _rec(7)
    r.chapters, r.sha256 = r.chapters[:1], "cd" * 32
    repo.save(r, "new text")                                       # re-save replaces chapters, sha and text
    assert repo.get(7).chapters == r.chapters and repo.get(7).sha256 == "cd" * 32 and repo.text(7) == "new text"


def _check_store(store):
    assert store.list_runs() == [] and store.get_run("r1") is None
    store.save_run(_run("r1"))
    store.save_run(_run("r2", "2026-12-02T10:00:00+00:00"))
    assert [r.id for r in store.list_runs()] == ["r2", "r1"]
    assert store.get_run("r1") == _run("r1")                       # lossless round trip
    store.save_run(_run("r1", "2026-12-03T10:00:00+00:00"))        # same id replaces
    assert [r.id for r in store.list_runs()] == ["r1", "r2"] and len(store.get_run("r1").results) == 2


def test_repo_sqlite(db_url):
    _check_repo(PgBookRepo(session_factory()))


def test_store_sqlite(db_url):
    _check_store(DbRunStore(session_factory()))


def test_repo_postgres(pg_url):
    from sqlalchemy import text as sql
    S = session_factory()
    with S.begin() as s:
        s.execute(sql("TRUNCATE books, eval_runs CASCADE"))
    _check_repo(PgBookRepo(S))
    _check_store(DbRunStore(S))


def test_selected_by_env(db_url, tmp_path, monkeypatch):
    deps.get_repo.cache_clear()
    assert isinstance(deps.get_repo(), PgBookRepo) and isinstance(default_store(), DbRunStore)
    deps.get_repo.cache_clear()
    monkeypatch.delenv("DATABASE_URL")
    monkeypatch.setenv("FOLIO_EVAL_DIR", str(tmp_path))
    assert isinstance(deps.make_repo(str(tmp_path)), JsonRepo) and isinstance(default_store(), JsonFileStore)


def test_import_json(db_url, tmp_path):
    from folio.ingest.repo_pg import import_json
    src = JsonRepo(tmp_path)
    src.save(_rec(7), "Chapter one.\nbody")
    src.save(_rec(3), "other")
    dest = PgBookRepo(session_factory())
    assert import_json(str(tmp_path), dest) == 2
    assert dest.get(7) == _rec(7) and dest.text(3) == "other"
