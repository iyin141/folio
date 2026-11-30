"""LangChain adapter: a RunnableLambda (prompt str -> structured dict) so graph nodes compose it with `|`."""
from __future__ import annotations


def make_json_runnable(runner, system: str, schema: dict):
    from langchain_core.runnables import RunnableLambda

    return RunnableLambda(lambda prompt: runner.run_json(prompt, system, schema).output)
