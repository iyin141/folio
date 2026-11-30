"""ClaudeReader: contracts.Reader on the Claude headless runner. `stream()` is the same call with token deltas."""
from __future__ import annotations

import os
from collections.abc import Iterator

from folio.contracts import Answer, Evidence

from .claude_headless import ClaudeRunner
from .prompt import SCHEMA, SYSTEM, build_prompt, to_answer

DEFAULT_MODEL = "claude-haiku-5-5"


class ClaudeReader:
    def __init__(self, runner=None, model: str | None = None, effort: str | None = None):
        self.model = model or os.environ.get("FOLIO_READER_MODEL", DEFAULT_MODEL)
        self.effort = effort
        self.runner = runner or ClaudeRunner(model=self.model, effort=effort)

    def answer(self, question: str, evidence: list[Evidence], options: list[str] | None = None) -> Answer:
        res = self.runner.run_json(build_prompt(question, evidence, options), SYSTEM, SCHEMA, self.model, self.effort)
        return to_answer(res.output, evidence, options, res)

    def stream(self, question: str, evidence: list[Evidence], options: list[str] | None = None
               ) -> Iterator[tuple[str, object]]:
        """Yields ("delta", text) per answer token, then ("answer", Answer)."""
        for kind, payload in self.runner.stream(build_prompt(question, evidence, options), SYSTEM, SCHEMA,
                                                self.model, self.effort):
            if kind == "delta":
                yield "delta", payload
            else:
                yield "answer", to_answer(payload.output, evidence, options, payload)
