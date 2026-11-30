"""OllamaReader: ablation reader against a local Ollama server (HTTP, OLLAMA_URL). Same Reader interface."""
from __future__ import annotations

import json
import os

import httpx

from folio.contracts import Answer, Evidence

from .claude_headless.runner import RunResult
from .prompt import SCHEMA, SYSTEM, build_prompt, to_answer


class OllamaReader:
    def __init__(self, model: str | None = None, url: str | None = None, client: httpx.Client | None = None,
                 timeout: float = 300.0):
        self.model = model or os.environ.get("OLLAMA_MODEL", "qwen2.5:3b-instruct")
        self.url = (url or os.environ.get("OLLAMA_URL", "http://localhost:11434")).rstrip("/")
        self.client = client or httpx.Client(timeout=timeout)

    def answer(self, question: str, evidence: list[Evidence], options: list[str] | None = None) -> Answer:
        r = self.client.post(f"{self.url}/api/chat", json={
            "model": self.model, "stream": False, "format": SCHEMA,
            "messages": [{"role": "system", "content": SYSTEM},
                         {"role": "user", "content": build_prompt(question, evidence, options)}]})
        r.raise_for_status()
        body = r.json()
        out = json.loads(body["message"]["content"])
        res = RunResult(tokens_in=int(body.get("prompt_eval_count") or 0), tokens_out=int(body.get("eval_count") or 0))
        return to_answer(out, evidence, options, res)  # local model: cost_usd_equiv stays 0
