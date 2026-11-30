"""Owner: B3a. Readers (Claude headless default, Ollama ablation), the ask graph. See docs/ORCHESTRATION.md."""
from .claude_reader import ClaudeReader
from .ollama_reader import OllamaReader

__all__ = ["ClaudeReader", "OllamaReader", "register_readers"]


def register_readers() -> None:
    """Make the readers available to the eval runner under "claude" and "ollama" (idempotent)."""
    from folio.eval.registry import register_reader

    register_reader("claude", ClaudeReader)
    register_reader("ollama", OllamaReader)


try:
    register_readers()
except ImportError:  # folio.eval not importable (its optional deps missing): never break the API process
    pass
