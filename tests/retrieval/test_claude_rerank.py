import json

from folio.ingest.repo import JsonRepo
from folio.reader.claude_headless import FakeRunner, RateLimited
from folio.retrieval.rerank import ClaudeReranker, resolve_reranker
from folio.retrieval.synopsis import generate


def test_claude_rerank_order_becomes_scores():
    r = FakeRunner([{"order": [3, 1, 3, 9]}])           # duplicate and out-of-range numbers are ignored
    s = ClaudeReranker(r).score("q", ["a", "b", "c"])
    assert sorted(range(3), key=lambda i: -s[i]) == [2, 0, 1] and r.calls == 1
    assert "[3] c" in r.prompts[0]
    assert ClaudeReranker(r).score("q", []) == [] and r.calls == 1
    assert isinstance(resolve_reranker("claude"), ClaudeReranker)


def test_synopses_resume_and_stop_on_rate_limit(tmp_path):
    from folio.contracts import Book
    from folio.ingest.repo import BookRecord
    repo = JsonRepo(tmp_path / "ingest")
    for i in (1, 2, 3):
        repo.save(BookRecord(book=Book(id=i, title=f"B{i}"), sha256="x", status="indexed"), f"text {i}")
    out = tmp_path / "syn.jsonl"
    assert generate(repo, out, FakeRunner([{"synopsis": " one "}, RateLimited("limit")])) == 1
    assert generate(repo, out, FakeRunner([{"synopsis": "two"}, {"synopsis": "three"}])) == 2
    lines = [json.loads(x) for x in out.read_text().splitlines()]
    assert [x["id"] for x in lines] == [1, 2, 3] and lines[0]["synopsis"] == "one"
