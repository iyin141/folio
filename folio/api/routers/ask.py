"""Owner: B3a. POST /ask: Server-Sent Events in the contract order (routing, retrieval, rerank?, token*, citations;
`error` on failure). `event:` = event name, `data:` = the event model as JSON.

Retriever and Reader come from FastAPI dependencies; tests override them. The default retriever is a stub until
the integration wires B1's real one (set `ask.RETRIEVER_FACTORY`)."""
from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from folio.contracts import AskEvent, AskRequest, Reader, Retriever
from folio.reader import ClaudeReader
from folio.reader.graph import ask_events, build_graph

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


@router.post("/ask")
def ask(req: AskRequest, retriever: Retriever = Depends(get_retriever), reader: Reader = Depends(get_reader)):
    graph = build_graph(retriever, reader)
    return StreamingResponse((sse(e) for e in ask_events(graph, req)), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
