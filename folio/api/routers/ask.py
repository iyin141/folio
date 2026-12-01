"""Owner: B3a. POST /ask: Server-Sent Events in the contract order (routing, retrieval, rerank?, token*, citations;
`error` on failure). `event:` = event name, `data:` = the event model as JSON.

Retriever and Reader come from FastAPI dependencies; tests override them. The default retriever is a stub until
the integration wires B1's real one (set `ask.RETRIEVER_FACTORY`)."""
from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from folio.contracts import AskEvent, AskRequest, Reader, Retriever
from folio.reader import ClaudeReader
from folio.reader.graph import ask_events, build_graph
from folio.uploads import scope
from folio.uploads.caps import Counters, get_counters
from folio.uploads.session import optional_owner

router = APIRouter()

RETRIEVER_FACTORY: Callable[[], Retriever] | None = None  # integration sets this to the real retriever


def get_retriever() -> Retriever:
    if RETRIEVER_FACTORY is None:
        raise HTTPException(503, "no retriever is wired into this deployment yet")
    return RETRIEVER_FACTORY()


@lru_cache(maxsize=1)
def get_reader() -> Reader:
    return ClaudeReader()


def sse(ev: AskEvent) -> str:
    return f"event: {ev.event}\ndata: {ev.model_dump_json()}\n\n"


class MeteredReader:
    """Counts one answer against the daily caps at the moment the reader is really called (retrieval has already
    streamed; a cache or "no evidence" short-circuit never reaches here). Over a cap or Redis down: RateLimited."""

    def __init__(self, inner, take: Callable[[], None]):
        self._inner, self._take = inner, take

    def answer(self, question, evidence, options=None):
        self._take()
        return self._inner.answer(question, evidence, options)

    def __getattr__(self, name):            # `stream` exists only when the inner reader has it (graph checks hasattr)
        if name == "stream" and hasattr(self._inner, "stream"):
            def stream(question, evidence, options=None):
                self._take()
                return self._inner.stream(question, evidence, options)
            return stream
        raise AttributeError(name)


@router.post("/ask")
def ask(req: AskRequest, request: Request, retriever: Retriever = Depends(get_retriever),
        reader: Reader = Depends(get_reader), counters: Counters = Depends(get_counters)):
    key = optional_owner(request)
    graph = build_graph(retriever, MeteredReader(reader, lambda: counters.take_ask(key)))
    events = ask_events(graph, req, scope.resolve(req.scope, key))
    return StreamingResponse((sse(e) for e in events), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
