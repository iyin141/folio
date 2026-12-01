"""web/lib/types.ts must mirror folio/contracts.py field for field, and both the UI mock's /ask stream and the real one
must parse into the contract event models."""
import json
import re
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import TypeAdapter

from folio import contracts as C
from folio.api.routers import ask as ask_router
from folio.uploads.caps import Counters, MemoryRedis, get_counters
from folio.reader import ClaudeReader
from folio.reader.claude_headless import FakeRunner
from folio.contracts import AskEvent, Book, BookHit, Chunk, Hit, RetrievalResult

ROOT = Path(__file__).parents[2]
TS = (ROOT / "web/lib/types.ts").read_text(encoding="utf-8")
EVENT_ADAPTER = TypeAdapter(AskEvent)


def ts_fields(name: str) -> set[str]:
    """Top-level property names of `export interface <name> {...}` (nested object types are skipped)."""
    m = re.search(rf"export interface {name}\b[^{{]*\{{", TS)
    i, depth, buf = m.end(), 1, []
    while depth:
        ch = TS[i]
        depth += (ch == "{") - (ch == "}")
        if depth == 1 and ch != "}":
            buf.append(ch)
        i += 1
    return set(re.findall(r"(\w+)\??\s*:", "".join(buf)))


def test_ts_types_mirror_contract_fields():
    for name in ["Book", "Chapter", "Chunk", "Hit", "BookHit", "Evidence", "Answer", "RoutingEvent", "RetrievalEvent",
                 "RerankEvent", "TokenEvent", "CitationsEvent", "ErrorEvent", "AskRequest"]:
        assert ts_fields(name) == set(getattr(C, name).model_fields), name


def parse_sse(text):
    out = []
    for block in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.split("\n"))
        out.append((lines["event"], json.loads(lines["data"])))
    return out


def test_ui_mock_sse_fixture_parses_as_contract_events():
    # regenerate: node --experimental-strip-types tests/api/fixtures/gen_ask_mock.mts > tests/api/fixtures/ask_mock_sse.txt
    runs = (ROOT / "tests/api/fixtures/ask_mock_sse.txt").read_text(encoding="utf-8").split("#--\n")
    runs = [r for r in runs if r.strip()]
    assert len(runs) == 2
    for run in runs:
        events = parse_sse(run)
        names = [n for n, _ in events]
        assert names[:2] == ["routing", "retrieval"] and names[-1] == "citations"
        assert ("rerank" in names) == ("event: rerank" in run)
        for n, data in events:
            ev = EVENT_ADAPTER.validate_python(data)
            assert ev.event == n
            assert set(data) == set(type(ev).model_fields), n      # no extra, no missing keys


class Retr:
    def retrieve(self, question, method, book_id=None):
        def hit(i, text):
            return Hit(chunk=Chunk(book_id=11, chapter_idx=0, chunk_idx=i, start_char=i * 50, end_char=i * 50 + len(text), text=text),
                       score=0.5, bm25=1.0, dense=0.2, fused=0.03, rerank=2.0)
        return RetrievalResult(routed_books=[BookHit(book=Book(id=11, title="A"), score=0.9)],
                               hits=[hit(0, "The fox is red."), hit(1, "The dog is blue.")])


def test_real_ask_stream_matches_ts_field_names():
    reader = ClaudeReader(runner=FakeRunner([{"answer": "Red.", "type": "answer", "evidence_ids": ["E1"], "confidence": 0.9}]))
    app = FastAPI()
    app.include_router(ask_router.router)
    app.dependency_overrides[ask_router.get_retriever] = lambda: Retr()
    app.dependency_overrides[ask_router.get_reader] = lambda: reader
    app.dependency_overrides[get_counters] = lambda: Counters(MemoryRedis())
    events = parse_sse(TestClient(app).post("/ask", json={"question": "colour?"}).text)
    assert [n for n, _ in events][:3] == ["routing", "retrieval", "rerank"]
    for n, data in events:
        ev = EVENT_ADAPTER.validate_python(data)
        assert set(data) == ts_fields(type(ev).__name__), n          # keys on the wire == keys the UI types declare
    hit = events[1][1]["hits"][0]
    assert set(hit) == ts_fields("Hit") and set(hit["chunk"]) == ts_fields("Chunk")
    cit = events[-1][1]
    assert set(cit["answer"]) == ts_fields("Answer") and set(cit["evidence"][0]) == ts_fields("Evidence")
