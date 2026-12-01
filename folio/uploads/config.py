"""Upload limits from the environment, read at call time (tests and compose change them without a reload)."""
from __future__ import annotations

import os
from pathlib import Path

ACCEPTED = [".txt", ".epub", ".pdf", ".docx"]


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def max_bytes() -> int: return _int("UPLOAD_MAX_BYTES", 20 * 1024 * 1024)
def per_session() -> int: return _int("UPLOADS_PER_SESSION", 10)
def per_day() -> int: return _int("UPLOADS_PER_DAY", 5)
def ttl_days() -> int: return _int("UPLOAD_TTL_DAYS", 7)
def asks_per_day() -> int: return _int("ASKS_PER_SESSION_PER_DAY", 20)
def asks_global() -> int: return _int("ASKS_GLOBAL_PER_DAY", 300)
def firecrawl_url() -> str | None: return (os.environ.get("FIRECRAWL_BASE_URL") or "").strip().rstrip("/") or None
def upload_dir() -> Path: return Path(os.environ.get("FOLIO_UPLOAD_DIR", "/app/data/uploads"))
