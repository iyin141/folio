"""LangGraph ask graph: retrieve -> build_evidence -> answer. Linear, bounded, deterministic (no planner loop).

Nodes push the /ask SSE events through LangGraph's custom stream writer, in the contract order:
routing, retrieval, rerank (only when rerank scores exist), token*, citations. `ask_events()` yields them.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import TypedDict

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph

from folio.contracts import (Answer, AskEvent, AskRequest, CitationsEvent, ErrorEvent, Evidence, Hit, MethodConfig,
                             Reader, RerankEvent, RetrievalEvent, RetrievalResult, Retriever, RoutingEvent,
                             TokenEvent)

from folio.uploads.caps import RateLimited  # noqa: E402

DEFAULT_METHOD = "two-stage"


class AskState(TypedDict, total=False):
    request: AskRequest
    owner: str | None
    method: MethodConfig
    result: RetrievalResult
    evidence: list[Evidence]
    answer: Answer


def build_evidence(hits: list[Hit]) -> list[Evidence]:
    """E1..En by a counter, in the order the hits will appear in the prompt."""
    return [Evidence(id=f"E{i}", chunk=h.chunk) for i, h in enumerate(hits, start=1)]


def default_resolve_method(name: str | None, budget: str | None) -> MethodConfig:
    from folio.eval.registry import get_method

    m = get_method(name or DEFAULT_METHOD)
    return m.model_copy(update={"budget": budget}) if budget else m


def build_graph(retriever: Retriever, reader: Reader,
                resolve_method: Callable[[str | None, str | None], MethodConfig] = default_resolve_method):
    def retrieve(state: AskState) -> AskState:
        req, emit = state["request"], get_stream_writer()
        method = resolve_method(req.method, req.budget)
        owner = state.get("owner")        # only passed when set, so a retriever without uploads keeps working
        result = (retriever.retrieve(req.question, method, req.book_id, owner=owner) if owner is not None
                  else retriever.retrieve(req.question, method, req.book_id))
        T = result.timings_ms or {}

        def stage(*keys: str) -> float | None:
            return round(sum(T.get(k, 0.0) for k in keys), 1) if any(k in T for k in keys) else None

        emit(RoutingEvent(books=result.routed_books, chosen=[b.book.id for b in result.routed_books], ms=stage("route")))
        emit(RetrievalEvent(hits=result.hits, ms=stage("embed_query", "passages", "raptor")))
        if any(h.rerank is not None for h in result.hits):
            emit(RerankEvent(hits=result.hits, ms=stage("rerank")))
        return {"method": method, "result": result}

    def evidence(state: AskState) -> AskState:
        return {"evidence": build_evidence(state["result"].hits)}

    def answer(state: AskState) -> AskState:
        emit, q, ev = get_stream_writer(), state["request"].question, state["evidence"]
        if not ev:  # nothing retrieved: do not spend a call
            ans = Answer(answer="No relevant passages were found.", type="not_found")
        elif hasattr(reader, "stream"):
            ans = None
            for kind, payload in reader.stream(q, ev):
                if kind == "delta":
                    emit(TokenEvent(text=payload))
                else:
                    ans = payload
        else:
            ans = reader.answer(q, ev)
            emit(TokenEvent(text=ans.answer))
        emit(CitationsEvent(answer=ans, evidence=[e for e in ev if e.id in set(ans.evidence_ids)]))
        return {"answer": ans}

    g = StateGraph(AskState)
    g.add_node("retrieve", retrieve)
    g.add_node("build_evidence", evidence)
    g.add_node("answer", answer)
    g.add_edge(START, "retrieve")
    g.add_edge("retrieve", "build_evidence")
    g.add_edge("build_evidence", "answer")
    g.add_edge("answer", END)
    return g.compile()


def ask_events(graph, request: AskRequest, owner: str | None = None) -> Iterator[AskEvent]:
    """Run the graph, yielding events as they happen; a failure becomes one ErrorEvent and the stream ends.
    owner: see folio.uploads.scope (None = shared library only)."""
    try:
        yield from graph.stream({"request": request, "owner": owner}, stream_mode="custom")
    except RateLimited as e:
        yield ErrorEvent(message=str(e), code="rate_limited")
    except Exception as e:  # noqa: BLE001 - surfaced to the client as an error event
        yield ErrorEvent(message=f"{type(e).__name__}: {e}")
