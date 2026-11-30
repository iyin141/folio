# B3a reader: new dependencies (pinned; installed in the reader venv, tests pass with them)

- langgraph==1.2.24
- langchain-core==1.8.5
- mcp==1.30.0

httpx, fastapi, pydantic are already in pyproject.toml (the Ollama reader and TestClient use them).
