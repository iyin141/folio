import os

import pytest
from alembic import command
from alembic.config import Config


@pytest.fixture
def db_url(tmp_path, monkeypatch):
    """A migrated SQLite database (same models and Alembic revisions as Postgres) with DATABASE_URL pointing at it."""
    url = f"sqlite:///{(tmp_path / 'folio.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    return url


@pytest.fixture
def pg_url(monkeypatch):
    """A real Postgres (TEST_DATABASE_URL, migrated by the test); skipped when unset."""
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL not set (needs a running Postgres)")
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    return url
