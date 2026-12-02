"""Cross-encoder rerankers behind one interface. The real one is onnxruntime + tokenizers (no torch, both already
pulled in by fastembed); models load on first use, never at import. Tests use FakeReranker.

    python -m folio.retrieval.rerank fetch minilm MODELS_DIR        # ranged download, then HF_HUB_OFFLINE=1
    python -m folio.retrieval.rerank bench MODELS_DIR minilm bge-m3  # CPU latency: 50 candidates of ~400 tokens
"""
from __future__ import annotations

import re
import sys
import time
from pathlib import Path
from typing import Protocol

# name -> (HF repo with ONNX exports, onnx file). int8-quantized files: smallest download and fastest on CPU.
MODELS: dict[str, tuple[str, str]] = {
    "minilm": ("Xenova/ms-marco-MiniLM-L-6-v2", "onnx/model_quantized.onnx"),
    "bge-m3": ("onnx-community/bge-reranker-v2-m3-ONNX", "onnx/model_quantized.onnx"),
}
DEFAULT_MODEL = "minilm"          # config value (FOLIO_RERANK_MODEL); see docs/progress/B3b-retrieval.md for the numbers
EXTRA_FILES = ("tokenizer.json", "config.json")


class Reranker(Protocol):
    def score(self, query: str, passages: list[str]) -> list[float]: ...


class FakeReranker:
    """Query-word overlap fraction: deterministic, distinct per passage, no model."""

    def score(self, query, passages):
        q = set(re.findall(r"\w+", query.lower()))
        return [len(q & set(re.findall(r"\w+", p.lower()))) / (len(q) or 1) + 1e-6 * i for i, p in enumerate(passages)]


class OnnxCrossEncoder:
    def __init__(self, model_dir, onnx_file: str = "onnx/model_quantized.onnx", max_length: int = 512,
                 batch: int = 16, threads: int | None = None):
        self.dir, self.onnx_file, self.max_length, self.batch, self.threads = Path(model_dir), onnx_file, max_length, batch, threads
        self._sess = self._tok = None

    def _load(self):
        if self._sess is None:
            import onnxruntime as ort
            from tokenizers import Tokenizer
            o = ort.SessionOptions()
            if self.threads:
                o.intra_op_num_threads = self.threads
            self._sess = ort.InferenceSession(str(self.dir / self.onnx_file), o, providers=["CPUExecutionProvider"])
            self._tok = Tokenizer.from_file(str(self.dir / "tokenizer.json"))
            self._tok.enable_truncation(self.max_length)
            self._tok.enable_padding()
            self._inputs = {i.name for i in self._sess.get_inputs()}
        return self._sess, self._tok

    def score(self, query, passages):
        import numpy as np
        sess, tok = self._load()
        out: list[float] = []
        for i in range(0, len(passages), self.batch):
            encs = tok.encode_batch([(query, p) for p in passages[i:i + self.batch]])
            feed = {"input_ids": np.array([e.ids for e in encs], dtype=np.int64),
                    "attention_mask": np.array([e.attention_mask for e in encs], dtype=np.int64)}
            if "token_type_ids" in self._inputs:
                feed["token_type_ids"] = np.array([e.type_ids for e in encs], dtype=np.int64)
            out.extend(float(x) for x in sess.run(None, feed)[0].reshape(len(encs), -1)[:, 0])
        return out


RERANK_SYSTEM = ("You rank passages by how well they help answer the question. Return `order`: the passage numbers, "
                 "most useful first. Include every number exactly once.")
RERANK_SCHEMA = {"type": "object", "properties": {"order": {"type": "array", "items": {"type": "integer"}}},
                 "required": ["order"], "additionalProperties": False}


class ClaudeReranker:
    """LLM rerank: one headless Claude (Haiku) call per query orders the candidates (OpenAI has no rerank API).
    Each call spends subscription usage: evals cap the questions (folio.eval.cli), stop at 98% of the window.
    Passages are cut to `max_chars` to bound the prompt."""

    def __init__(self, runner=None, max_chars: int = 1500):
        self._runner, self.max_chars = runner, max_chars

    def score(self, query, passages):
        if not passages:
            return []
        if self._runner is None:
            from folio.reader.claude_headless.runner import ClaudeRunner
            self._runner = ClaudeRunner()
        prompt = f"Question: {query}\n\n" + "\n\n".join(f"[{i + 1}] {p[:self.max_chars]}" for i, p in enumerate(passages))
        order = self._runner.run_json(prompt, RERANK_SYSTEM, RERANK_SCHEMA).output["order"]
        n, scores = len(passages), [-1.0 - 1e-6 * i for i in range(len(passages))]   # unranked: last, input order
        seen: set[int] = set()
        for rank, k in enumerate(order):
            if 1 <= k <= n and k not in seen:
                seen.add(k)
                scores[k - 1] = float(n - rank)
        return scores


def resolve_reranker(name: str | None, models_dir: str | None = None) -> Reranker:
    """name = a MODELS key (weights under models_dir/<name>) or a directory holding onnx/model_quantized.onnx
    and tokenizer.json. 'fake' gives FakeReranker, 'claude' the Haiku LLM reranker."""
    name = name or DEFAULT_MODEL
    if name == "fake":
        return FakeReranker()
    if name == "claude":
        return ClaudeReranker()
    if name in MODELS:
        return OnnxCrossEncoder(Path(models_dir or "models") / name, MODELS[name][1])
    return OnnxCrossEncoder(name)


def fetch_reranker(name: str, models_dir) -> Path:
    from folio.ingest.gutenberg import Downloader
    repo, onnx = MODELS[name]
    dl, dest = Downloader(min_interval=0.2, chunk=4 * 1024 * 1024, retries=8), Path(models_dir) / name
    for f in (onnx, *EXTRA_FILES):
        if not (dest / f).exists():
            dl.fetch(f"https://huggingface.co/{repo}/resolve/main/{f}", dest / f)
    return dest


def bench(models_dir, names: list[str], n: int = 50, tokens: int = 400, runs: int = 3) -> dict[str, dict]:
    """Rerank n synthetic passages of `tokens` single-token words with each model; seconds per query, CPU."""
    import random

    from tokenizers import Tokenizer
    res = {}
    for name in names:
        r = resolve_reranker(name, models_dir)
        tok = Tokenizer.from_file(str(r.dir / "tokenizer.json"))
        vocab = sorted(w for w in tok.get_vocab() if w.isalpha() and w.islower() and len(w) > 2)
        rnd = random.Random(0)
        passages = [" ".join(rnd.choices(vocab, k=tokens - 12)) for _ in range(n)]     # ~tokens after specials + query
        q = "who finds the hidden letter in the old house"
        t = time.perf_counter()
        r.score(q, passages[:2])                                                       # load + warm-up
        load = time.perf_counter() - t
        times = []
        for _ in range(runs):
            t = time.perf_counter()
            r.score(q, passages)
            times.append(time.perf_counter() - t)
        res[name] = {"load_s": round(load, 2), "rerank_s_per_query": [round(x, 2) for x in times],
                     "median_s": round(sorted(times)[len(times) // 2], 2)}
    return res


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "fetch":
        print(fetch_reranker(sys.argv[2], sys.argv[3]))
    elif cmd == "bench":
        import json
        print(json.dumps(bench(sys.argv[2], sys.argv[3:]), indent=1))
