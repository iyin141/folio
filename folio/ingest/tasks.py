"""Celery tasks, queue `ingest` (worker routes folio.ingest.tasks.* there). The plain functions work without a
broker; tasks are registered only when B0's Celery app (folio.worker) is importable, so tests never need Celery."""
from __future__ import annotations

import os
from pathlib import Path


def ingest_top(n: int, required: list[int] | None = None, root: str | None = None, mirror: str | None = None) -> dict[str, int]:
    from . import gutenberg as g
    from .embed import make_embedder
    from .index import make_client
    from .pipeline import ingest_many
    from .deps import make_repo
    r = Path(root or os.getenv("FOLIO_INGEST_DIR", "data/ingest"))
    dl = g.Downloader()
    entries = g.select_books(g.fetch_catalog(r, dl), n, required or [])
    url = os.getenv("QDRANT_URL")
    return ingest_many(entries, r, make_repo(str(r)), make_client(url=url, path=None if url else str(r / "qdrant")),
                       make_embedder(cache_dir=os.getenv("FOLIO_MODEL_CACHE"), local_files_only=os.getenv("HF_HUB_OFFLINE") == "1"), dl, mirror)


def ingest_ids(ids: list[int], root: str | None = None, mirror: str | None = None) -> dict[str, int]:
    """Fetch + index exactly these Gutenberg ids."""
    return ingest_top(0, ids, root, mirror)


def _register() -> None:
    try:
        from folio import worker
        app = getattr(worker, "celery_app", None) or worker.app
    except Exception:                       # no worker module yet, or celery not installed
        return
    app.task(name="folio.ingest.tasks.ingest_ids")(ingest_ids)
    app.task(name="folio.ingest.tasks.ingest_top")(ingest_top)


_register()
