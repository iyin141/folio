import json
import logging

import httpx

from folio.contracts import Chunk, Evidence
from folio.reader import ClaudeReader, OllamaReader
from folio.reader.claude_headless import FakeRunner


def ev(n):
    return [Evidence(id=f"E{i}", chunk=Chunk(book_id=1, chapter_idx=0, chunk_idx=i, start_char=0, end_char=5, text=f"passage {i}"))
            for i in range(1, n + 1)]


def reader(out, **kw):
    fr = FakeRunner([out], cost_usd=0.002, tokens_in=300, tokens_out=20)
    return ClaudeReader(runner=fr, **kw), fr


def test_answer_fields_and_usage():
    r, fr = reader({"answer": "red", "type": "answer", "evidence_ids": ["E2", "E1"], "confidence": 0.8})
    a = r.answer("what colour?", ev(3))
    assert (a.answer, a.type, a.evidence_ids, a.confidence) == ("red", "answer", ["E2", "E1"], 0.8)
    assert (a.tokens_in, a.tokens_out, a.cost_usd_equiv) == (300, 20, 0.002)
    p = fr.prompts[0]
    assert "[E1] passage 1" in p and "[E3] passage 3" in p and "what colour?" in p
    assert fr.schemas[0]["required"][:2] == ["answer", "type"]


def test_unknown_ids_dropped_and_logged(caplog):
    r, _ = reader({"answer": "x", "type": "answer", "evidence_ids": ["E1", "E9", "E1"], "confidence": 5})
    with caplog.at_level(logging.WARNING):
        a = r.answer("q", ev(2))
    assert a.evidence_ids == ["E1"] and a.confidence == 1.0 and "E9" in caplog.text


def test_not_found_path():
    r, _ = reader({"answer": "not in the text", "type": "not_found", "evidence_ids": ["E1"], "confidence": 0.9})
    a = r.answer("q", ev(2))
    assert a.type == "not_found" and a.evidence_ids == []


def test_multiple_choice():
    r, fr = reader({"answer": "B", "type": "answer", "evidence_ids": ["E1"], "confidence": 0.7, "choice": 1})
    a = r.answer("q", ev(1), ["red", "blue", "green", "pink"])
    assert a.choice == 1 and "0. red" in fr.prompts[0] and "3. pink" in fr.prompts[0]
    r, _ = reader({"answer": "B", "type": "answer", "evidence_ids": [], "confidence": 0.7, "choice": 9})
    assert r.answer("q", ev(1), ["a", "b"]).choice is None          # out of range
    r, _ = reader({"answer": "B", "type": "answer", "evidence_ids": [], "confidence": 0.7, "choice": 0})
    assert r.answer("q", ev(1)).choice is None                      # no options given


def test_default_model_env(monkeypatch):
    monkeypatch.setenv("FOLIO_READER_MODEL", "claude-test-1")
    assert ClaudeReader(runner=FakeRunner()).model == "claude-test-1"
    monkeypatch.delenv("FOLIO_READER_MODEL")
    assert ClaudeReader(runner=FakeRunner()).model == "claude-haiku-5-5"


def test_stream_yields_tokens_then_answer():
    r, _ = reader({"answer": "the fox is red", "type": "answer", "evidence_ids": ["E1"], "confidence": 0.9})
    items = list(r.stream("q", ev(1)))
    assert "".join(p for k, p in items if k == "delta") == "the fox is red" and items[-1][0] == "answer"


def test_registered_in_eval_registry():
    from folio.eval.registry import get_reader
    assert isinstance(get_reader("claude"), ClaudeReader) and isinstance(get_reader("ollama"), OllamaReader)


def test_ollama_reader_mock_transport():
    seen = {}

    def handler(request: httpx.Request):
        seen.update(json.loads(request.content), url=str(request.url))
        content = json.dumps({"answer": "red", "type": "answer", "evidence_ids": ["E1", "E7"], "confidence": 0.6, "choice": 0})
        return httpx.Response(200, json={"message": {"content": content}, "prompt_eval_count": 50, "eval_count": 4})

    r = OllamaReader(model="m", url="http://ollama:11434/", client=httpx.Client(transport=httpx.MockTransport(handler)))
    a = r.answer("q", ev(2), ["x", "y"])
    assert seen["url"] == "http://ollama:11434/api/chat" and seen["model"] == "m" and seen["format"]["type"] == "object"
    assert (a.evidence_ids, a.choice, a.tokens_in, a.tokens_out, a.cost_usd_equiv) == (["E1"], 0, 50, 4, 0.0)
