"""Process-wide wiring for the API routers. Tests override get_repo / get_retriever via app.dependency_overrides.
Nothing heavy is imported or loaded here until a request needs it."""
from __future__ import annotations

import os
from functools import lru_cache

from folio.contracts import Retriever

from .repo import BookRepo, JsonRepo

DATA_DIR = os.getenv("FOLIO_INGEST_DIR", "data/ingest")


@lru_cache
def get_repo() -> BookRepo:
    return JsonRepo(DATA_DIR)


@lru_cache
def get_retriever() -> Retriever:
    from .embed import FastEmbedEmbedder
    from .index import make_client
    from .search import QdrantRetriever
    client = make_client(url=os.getenv("QDRANT_URL"), path=None if os.getenv("QDRANT_URL") else f"{DATA_DIR}/qdrant")
    return QdrantRetriever(client, FastEmbedEmbedder(cache_dir=os.getenv("FOLIO_MODEL_CACHE"),
                                                     local_files_only=os.getenv("HF_HUB_OFFLINE") == "1"))
