"""Prompt, output schema and answer validation shared by every reader (Claude, Ollama)."""
from __future__ import annotations

import logging

from folio.contracts import Answer, Evidence

from .claude_headless.runner import RunResult

logger = logging.getLogger(__name__)

SYSTEM = (
    "You answer questions about books using ONLY the numbered evidence passages in the user message. "
    "Cite the passages you used by their ids (E1, E2, ...) in evidence_ids; never invent an id. "
    "If the evidence does not contain the answer, set type to \"not_found\", give a short answer saying so, "
    "and leave evidence_ids empty. confidence is a number from 0 to 1. "
    "For a multiple-choice question set choice to the 0-based index of the best option, otherwise choice is null. "
    "Keep the answer short and direct."
)

# `answer` first so streaming can show it while the rest is still being generated.
SCHEMA: dict = {
    "type": "object",
    "properties": {
        "answer": {"type": "string"},
        "type": {"type": "string", "enum": ["answer", "not_found"]},
        "evidence_ids": {"type": "array", "items": {"type": "string"}},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "choice": {"type": ["integer", "null"]},
    },
    "required": ["answer", "type", "evidence_ids", "confidence"],
}


def build_prompt(question: str, evidence: list[Evidence], options: list[str] | None = None) -> str:
    """Evidence goes in as given: ids are whatever the caller assigned (E1..En in prompt order)."""
    parts = ["Evidence passages:"]
    parts += [f"[{e.id}] {e.chunk.text}" for e in evidence] or ["(none)"]
    parts += ["", f"Question: {question}"]
    if options:
        parts += ["Options:"] + [f"{i}. {o}" for i, o in enumerate(options)]
    return "\n".join(parts)


def to_answer(out: dict, evidence: list[Evidence], options: list[str] | None, res: RunResult | None = None) -> Answer:
    """Validate the model's JSON against the evidence it was given. Unknown ids are dropped (and logged)."""
    valid = {e.id for e in evidence}
    ids = [str(i) for i in (out.get("evidence_ids") or [])]
    kept = list(dict.fromkeys(i for i in ids if i in valid))
    if len(kept) != len(set(ids)):
        logger.warning("reader cited unknown evidence ids %s (valid: %s)", sorted(set(ids) - valid), sorted(valid))
    typ = "not_found" if out.get("type") == "not_found" else "answer"
    choice = out.get("choice")
    if not options or not isinstance(choice, int) or isinstance(choice, bool) or not 0 <= choice < len(options):
        choice = None
    try:
        conf = min(1.0, max(0.0, float(out.get("confidence") or 0.0)))
    except (TypeError, ValueError):
        conf = 0.0
    if typ == "not_found":
        kept = []
    return Answer(answer=str(out.get("answer") or ""), type=typ, evidence_ids=kept, confidence=conf, choice=choice,
                  tokens_in=res.tokens_in if res else 0, tokens_out=res.tokens_out if res else 0,
                  cost_usd_equiv=res.cost_usd if res else 0.0)
