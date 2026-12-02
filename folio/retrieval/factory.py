"""build_retriever(settings) -> Retriever, for `folio.api.routers.ask.RETRIEVER_FACTORY = build_retriever`.
Cached per settings (ask.py calls the factory on every request). Nothing heavy loads until the first query:
the embedder and the cross-encoder are lazy, the Qdrant client opens at build time.

Env: FOLIO_EMBEDDINGS (api | fastembed | fake) and EMBEDDINGS_* (folio.ingest.embed.make_embedder), QDRANT_URL | FOLIO_INGEST_DIR (local store at <dir>/qdrant, as B1), FOLIO_MODEL_CACHE (embedder cache),
HF_HUB_OFFLINE=1, FOLIO_RERANK_MODEL (minilm | bge-m3 | claude | fake | dir), FOLIO_RERANK_DIR (models dir),
FOLIO_RAPTOR_DIR (tree cache; unset = no RAPTOR trees)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache

from folio.contracts import Retriever


@dataclass(frozen=True)
class RetrievalSettings:
    qdrant_url: str | None = None
    ingest_dir: str = "data/ingest"
    model_cache: str | None = None
    offline: bool = False
    rerank_model: str = "minilm"
    rerank_dir: str = "models"
    raptor_dir: str | None = None

    @classmethod
    def from_env(cls, env=os.environ) -> "RetrievalSettings":
        return cls(qdrant_url=env.get("QDRANT_URL") or None, ingest_dir=env.get("FOLIO_INGEST_DIR", "data/ingest"),
                   model_cache=env.get("FOLIO_MODEL_CACHE") or None, offline=env.get("HF_HUB_OFFLINE") == "1",
                   rerank_model=env.get("FOLIO_RERANK_MODEL", "minilm"), rerank_dir=env.get("FOLIO_RERANK_DIR", "models"),
                   raptor_dir=env.get("FOLIO_RAPTOR_DIR") or None)


@lru_cache(maxsize=4)
def _build(s: RetrievalSettings) -> Retriever:
    from folio.ingest.embed import make_embedder
    from folio.ingest.index import make_client

    from .pipeline import TwoStageRetriever
    from .raptor import JsonTreeStore
    from .rerank import resolve_reranker
    client = make_client(url=s.qdrant_url, path=None if s.qdrant_url else f"{s.ingest_dir}/qdrant")
    from folio.ingest.embed import model_name
    from folio.ingest.index import COLLECTION, check_collection

    from .routing import BOOKS
    emb = make_embedder(cache_dir=s.model_cache, local_files_only=s.offline)
    for name in (COLLECTION, BOOKS):
        if client.collection_exists(name):
            check_collection(client, name, emb.dim, model_name(emb))   # a collection of another model fails here, loudly
    return TwoStageRetriever(client, emb, resolve_reranker(s.rerank_model, s.rerank_dir),
                             trees=JsonTreeStore(s.raptor_dir) if s.raptor_dir else None)


def build_retriever(settings: RetrievalSettings | None = None) -> Retriever:
    return _build(settings or RetrievalSettings.from_env())
