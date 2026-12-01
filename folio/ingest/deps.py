"""Process-wide wiring for the API routers. Tests override get_repo / get_retriever via app.dependency_overrides.
Nothing heavy is imported or loaded here until a request needs it."""
from __future__ import annotations

import os
from functools import lru_cache

from folio.contracts import Retriever

from .repo import BookRepo, JsonRepo

DATA_DIR = os.getenv("FOLIO_INGEST_DIR", "data/ingest")


def make_repo(root: str = DATA_DIR) -> BookRepo:
    """DATABASE_URL set -> Postgres (B0 schema, text in book_texts); otherwise JSON files under `root`."""
    if os.getenv("DATABASE_URL"):
        from folio.db.session import session_factory

        from .repo_pg import PgBookRepo
        return PgBookRepo(session_factory())
    return JsonRepo(root)


@lru_cache
def get_repo() -> BookRepo:
    return make_repo()


@lru_cache
def get_qdrant():
    from .index import make_client
    return make_client(url=os.getenv("QDRANT_URL"), path=None if os.getenv("QDRANT_URL") else f"{DATA_DIR}/qdrant")


@lru_cache
def get_embedder():
    from .embed import FastEmbedEmbedder
    return FastEmbedEmbedder(cache_dir=os.getenv("FOLIO_MODEL_CACHE"), local_files_only=os.getenv("HF_HUB_OFFLINE") == "1")


@lru_cache
def get_retriever() -> Retriever:
    from .search import QdrantRetriever
    return QdrantRetriever(get_qdrant(), get_embedder())
