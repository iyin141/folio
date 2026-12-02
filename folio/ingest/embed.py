"""Embedders: one interface. LangChainEmbedder (hosted API, the default), FastEmbedEmbedder (local bge-small; its BM25
sparse side is used by every embedder) and a deterministic fake for tests. Choose with make_embedder()."""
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

    def __init__(self, cache_dir: str | None = None, local_files_only: bool = False, threads: int | None = None):
        self._kw = {"cache_dir": cache_dir, "local_files_only": local_files_only, "threads": threads}
        self._d = self._s = None

    def _dense(self):
        if self._d is None:
            from fastembed import TextEmbedding
            self._d = TextEmbedding(DENSE_MODEL, **self._kw)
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


class QueryCache:
    """On-disk vector cache keyed by (model, sha256(text)): SQLite, float32 blobs. Re-running an eval then makes no
    API calls for questions it has seen."""

    def __init__(self, path: str):
        import os
        import sqlite3
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute("CREATE TABLE IF NOT EXISTS v (k TEXT PRIMARY KEY, vec BLOB)")

    @staticmethod
    def key(model: str, text: str) -> str:
        return model + ":" + hashlib.sha256(text.encode()).hexdigest()

    def get(self, k: str) -> list[float] | None:
        import array
        row = self._db.execute("SELECT vec FROM v WHERE k=?", (k,)).fetchone()
        return array.array("f", row[0]).tolist() if row else None

    def put(self, k: str, vec: list[float]) -> None:
        import array
        self._db.execute("INSERT OR REPLACE INTO v VALUES (?, ?)", (k, array.array("f", vec).tobytes()))
        self._db.commit()


def _retryable(e: Exception) -> bool:
    code = getattr(e, "status_code", None) or getattr(getattr(e, "response", None), "status_code", None)
    return code == 429 or (isinstance(code, int) and code >= 500)


class LangChainEmbedder:
    """Dense vectors from any langchain_core Embeddings (a hosted API); sparse BM25 stays local (fastembed
    tokenise + stem, no neural model; no embeddings API returns Qdrant BM25 vectors).

    Each text is embedded once: ingest stores vectors in Qdrant, queries go through `cache` (QueryCache)."""

    def __init__(self, lc, model: str, dim: int | None = None, batch: int = 128, sparse=None,
                 cache: QueryCache | None = None, retries: int = 6, sleep=None):
        import time
        self.lc, self.model, self.batch, self.retries = lc, model, batch, retries
        self._dim, self._sparse_emb, self.cache = dim, sparse, cache
        self._sleep = sleep or time.sleep

    def _call(self, fn, arg):
        for attempt in range(self.retries + 1):
            try:
                return fn(arg)
            except Exception as e:
                if attempt == self.retries or not _retryable(e):
                    raise
                self._sleep(min(60.0, 2.0 ** attempt))

    @property
    def dim(self) -> int:
        if self._dim is None:
            self._dim = len(self.dense_query("dim"))
        return self._dim

    def dense(self, texts):
        out: list[list[float]] = []
        for i in range(0, len(texts), self.batch):
            out.extend(self._call(self.lc.embed_documents, texts[i:i + self.batch]))
        return out

    def dense_query(self, text):
        k = QueryCache.key(self.model, text)
        if self.cache and (hit := self.cache.get(k)) is not None:
            return hit
        v = self._call(self.lc.embed_query, text)
        if self.cache:
            self.cache.put(k, v)
        return v

    def _sp(self):
        if self._sparse_emb is None:
            self._sparse_emb = FastEmbedEmbedder()
        return self._sparse_emb

    def sparse(self, texts):
        return self._sp().sparse(texts)

    def sparse_query(self, text):
        return self._sp().sparse_query(text)


def _lc_embeddings(provider: str, model: str, dim: int | None):
    """Provider package imported lazily; add a provider here and pin its langchain package."""
    if provider == "openai":
        from langchain_openai import OpenAIEmbeddings
        # no tiktoken length check: units are far under the 8191-token limit, and it downloads a BPE file at first use
        return OpenAIEmbeddings(model=model, check_embedding_ctx_length=False, **({"dimensions": dim} if dim else {}))
    raise ValueError(f"unknown EMBEDDINGS_PROVIDER {provider!r}")


def make_embedder(kind: str | None = None, env=None, **fastembed_kw):
    """FOLIO_EMBEDDINGS=api (default) | fastembed | fake. api: EMBEDDINGS_PROVIDER (openai), EMBEDDINGS_MODEL
    (text-embedding-3-small), EMBEDDINGS_DIM (optional), EMBEDDINGS_BATCH (128), the provider's key
    (OPENAI_API_KEY); query vectors cached under FOLIO_EMB_CACHE (data/emb_cache)."""
    import os
    env = os.environ if env is None else env
    kind = kind or env.get("FOLIO_EMBEDDINGS", "api")
    if kind == "fake":
        return FakeEmbedder()
    sparse = FastEmbedEmbedder(**fastembed_kw)
    if kind == "fastembed":
        return sparse
    if kind != "api":
        raise ValueError(f"unknown FOLIO_EMBEDDINGS {kind!r}")
    provider = env.get("EMBEDDINGS_PROVIDER", "openai")
    model = env.get("EMBEDDINGS_MODEL", "text-embedding-3-small")
    dim = int(env["EMBEDDINGS_DIM"]) if env.get("EMBEDDINGS_DIM") else None
    cache_dir = env.get("FOLIO_EMB_CACHE", "data/emb_cache")
    return LangChainEmbedder(_lc_embeddings(provider, model, dim), f"{provider}/{model}", dim,
                             int(env.get("EMBEDDINGS_BATCH", "128")), sparse, QueryCache(os.path.join(cache_dir, "queries.sqlite")))


def model_name(emb) -> str:
    """Name stored on every point, so a query embedder of another model fails loudly."""
    return getattr(emb, "model", None) or (DENSE_MODEL if isinstance(emb, FastEmbedEmbedder) else "fake")
