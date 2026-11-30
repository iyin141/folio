"""Embedders: one interface, a real fastembed implementation (lazy import) and a deterministic fake for tests."""
from __future__ import annotations

import hashlib
import math
import re
from typing import Protocol

DENSE_MODEL = "BAAI/bge-small-en-v1.5"      # 384-d
SPARSE_MODEL = "Qdrant/bm25"
DENSE_DIM = 384
SparseVec = tuple[list[int], list[float]]


class Embedder(Protocol):
    dim: int

    def dense(self, texts: list[str]) -> list[list[float]]: ...
    def dense_query(self, text: str) -> list[float]: ...
    def sparse(self, texts: list[str]) -> list[SparseVec]: ...
    def sparse_query(self, text: str) -> SparseVec: ...


class FastEmbedEmbedder:
    """bge-small dense + fastembed BM25 sparse. Models load on first use, never at import.

    Offline use: pass cache_dir and local_files_only=True (and set HF_HUB_OFFLINE=1); fetch the model files
    first with folio.ingest.hf_fetch (huggingface_hub stalls on this network)."""

    dim = DENSE_DIM

    def __init__(self, cache_dir: str | None = None, local_files_only: bool = False, threads: int | None = None,
                 providers: list[str] | None = None):
        """providers: onnxruntime providers for the dense model, e.g. ["CUDAExecutionProvider"] on the GPU notebook
        (needs fastembed-gpu); None = CPU. The BM25 sparse model is CPU only and ignores it."""
        self._kw = {"cache_dir": cache_dir, "local_files_only": local_files_only, "threads": threads}
        self._providers = providers
        self._d = self._s = None

    def _dense(self):
        if self._d is None:
            from fastembed import TextEmbedding
            self._d = TextEmbedding(DENSE_MODEL, **self._kw, **({"providers": self._providers} if self._providers else {}))
        return self._d

    def _sparse(self):
        if self._s is None:
            from fastembed import SparseTextEmbedding
            self._s = SparseTextEmbedding(SPARSE_MODEL, **self._kw)
        return self._s

    def dense(self, texts):
        return [v.tolist() for v in self._dense().passage_embed(texts)]

    def dense_query(self, text):
        return next(iter(self._dense().query_embed(text))).tolist()

    def sparse(self, texts):
        return [(e.indices.tolist(), e.values.tolist()) for e in self._sparse().passage_embed(texts)]

    def sparse_query(self, text):
        e = next(iter(self._sparse().query_embed(text)))
        return e.indices.tolist(), e.values.tolist()


class FakeEmbedder:
    """Hashing-trick embedder with the real interface: word overlap gives similarity, so tests can assert rankings."""

    def __init__(self, dim: int = DENSE_DIM):
        self.dim = dim

    @staticmethod
    def _words(t: str) -> list[str]:
        return re.findall(r"\w+", t.lower())

    @staticmethod
    def _h(w: str, mod: int) -> int:
        return int.from_bytes(hashlib.md5(w.encode()).digest()[:4], "little") % mod

    def _dense1(self, t: str) -> list[float]:
        v = [0.0] * self.dim
        for w in self._words(t):
            v[self._h(w, self.dim)] += 1.0
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / n for x in v]

    def dense(self, texts):
        return [self._dense1(t) for t in texts]

    def dense_query(self, text):
        return self._dense1(text)

    def _sparse1(self, t: str) -> SparseVec:
        tf: dict[int, float] = {}
        for w in self._words(t):
            i = self._h(w, 1 << 30)
            tf[i] = tf.get(i, 0.0) + 1.0
        return list(tf), list(tf.values())

    def sparse(self, texts):
        return [self._sparse1(t) for t in texts]

    def sparse_query(self, text):
        i, v = self._sparse1(text)
        return i, [1.0] * len(v)
