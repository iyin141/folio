import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from folio.api.routers import ask as ask_router
from folio.contracts import AskRequest, RetrievalResult
from folio.reader import ClaudeReader
from folio.reader.claude_headless import FakeRunner
from folio.reader.graph import ask_events, build_evidence, build_graph
from folio.uploads.caps import Counters, MemoryRedis, get_counters

from .conftest import FakeRetriever

OUT = {"answer": "The fox is red and the cat is green.", "type": "answer", "evidence_ids": ["E3", "E1", "E8"], "confidence": 0.9}


def make_reader(out=OUT):
    return ClaudeReader(runner=FakeRunner([dict(out)], cost_usd=0.001, tokens_in=100, tokens_out=9))


def test_evidence_ids_distinct_in_prompt_order(retriever):
    ev = build_evidence(retriever.retrieve("q", None).hits)
    assert [e.id for e in ev] == ["E1", "E2", "E3"] and len({e.chunk.chunk_idx for e in ev}) == 3


def test_graph_events_order_and_citations_map_to_chunks(retriever):
    reader = make_reader()
    events = list(ask_events(build_graph(retriever, reader), AskRequest(question="colours?", method="hybrid", budget="2k")))
    names = [e.event for e in events]
    assert names[:2] == ["routing", "retrieval"] and "rerank" not in names and names[-1] == "citations"
    assert set(names[2:-1]) == {"token"}
    assert events[0].chosen == [11, 22]
    cit = events[-1]
    assert cit.answer.evidence_ids == ["E3", "E1"]                      # E8 is not a given id: dropped
    by_id = {e.id: e.chunk for e in cit.evidence}
    assert by_id["E1"].text == "The fox is red." and by_id["E3"].text == "The cat is green." and by_id["E3"].book_id == 22
    q, method, book = retriever.calls[0]
    assert (method.name, method.budget, book) == ("hybrid", "2k", None)
    assert "[E1] The fox is red." in reader.runner.prompts[0] and "[E3] The cat is green." in reader.runner.prompts[0]
    assert "".join(e.text for e in events if e.event == "token") == OUT["answer"]


def test_rerank_event_only_with_scores():
    events = list(ask_events(build_graph(FakeRetriever(rerank=True), make_reader()), AskRequest(question="q")))
    assert [e.event for e in events][:3] == ["routing", "retrieval", "rerank"]


def test_no_hits_skips_reader():
    class Empty:
        def retrieve(self, q, m, b=None):
            return RetrievalResult()

    reader = make_reader()
    events = list(ask_events(build_graph(Empty(), reader), AskRequest(question="q")))
    assert events[-1].answer.type == "not_found" and reader.runner.calls == 0


def _client(retriever, reader):
    app = FastAPI()
    app.include_router(ask_router.router)
    app.dependency_overrides[ask_router.get_retriever] = lambda: retriever
    app.dependency_overrides[ask_router.get_reader] = lambda: reader
    app.dependency_overrides[get_counters] = lambda: Counters(MemoryRedis())
    return TestClient(app)


def parse_sse(text):
    out = []
    for block in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.split("\n"))
        out.append((lines["event"], json.loads(lines["data"])))
    return out


def test_ask_sse_stream(retriever):
    r = _client(retriever, make_reader()).post("/ask", json={"question": "colours?"})
    assert r.headers["content-type"].startswith("text/event-stream")
    ev = parse_sse(r.text)
    names = [n for n, _ in ev]
    assert names[0] == "routing" and names[1] == "retrieval" and names[-1] == "citations"
    assert all(d["event"] == n for n, d in ev)
    assert ev[-1][1]["answer"]["evidence_ids"] == ["E3", "E1"]
    assert [e["id"] for e in ev[-1][1]["evidence"]] == ["E1", "E3"]


def test_ask_error_event(retriever):
    class Boom:
        def answer(self, *a, **k):
            raise RuntimeError("claude down")

    ev = parse_sse(_client(retriever, Boom()).post("/ask", json={"question": "q"}).text)
    assert ev[-1][0] == "error" and "claude down" in ev[-1][1]["message"]


def test_ask_validation_and_unwired_retriever(retriever):
    assert _client(retriever, make_reader()).post("/ask", json={"question": ""}).status_code == 422
    app = FastAPI()
    app.include_router(ask_router.router)
    assert TestClient(app).post("/ask", json={"question": "q"}).status_code == 503
