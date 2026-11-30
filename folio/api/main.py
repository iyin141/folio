"""Production entrypoint: `uvicorn folio.api.main:app`. Wires the real retriever (built on the first /ask because it
loads models). Tests use folio.api.app.create_app() and override the dependency instead."""
from folio.api.app import create_app
from folio.api.routers import ask


def _default_retriever():
    from folio.retrieval.factory import build_retriever
    return build_retriever()


app = create_app()
ask.RETRIEVER_FACTORY = _default_retriever

# Eval runs: Postgres when DATABASE_URL is set, else the JSON files (same rule as the book repo).
from folio.api.routers import eval as _eval  # noqa: E402
from folio.eval.store_pg import default_store  # noqa: E402

app.dependency_overrides[_eval.get_store] = default_store
