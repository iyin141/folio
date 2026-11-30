"""Production entrypoint: `uvicorn folio.api.main:app`. Wires the real retriever (built on the first /ask because it
loads models). Tests use folio.api.app.create_app() and override the dependency instead."""
from folio.api.app import create_app
from folio.api.routers import ask


def _default_retriever():
    from folio.retrieval.factory import build_retriever
    return build_retriever()


app = create_app()
ask.RETRIEVER_FACTORY = _default_retriever
