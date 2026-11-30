"""Error classes and the retry policy of the headless runner."""
from __future__ import annotations


class ClaudeError(Exception):
    pass


class RateLimited(ClaudeError):
    """Backoff and retry (up to 2 retries)."""


class AuthExpired(ClaudeError):
    """The CLI login needs renewing. Never retried."""


class BadOutput(ClaudeError):
    """stdout was not the JSON we asked for. Retried once."""


class ClaudeTimeout(ClaudeError):
    """Retried once."""


def classify(text: str, code: int = 1) -> ClaudeError:
    t = text.lower()
    if "rate limit" in t or "usage limit" in t or "429" in t or "overloaded" in t:
        return RateLimited(f"claude reported a rate/usage limit (exit {code})")
    if "not logged in" in t or "please run /login" in t or "unauthorized" in t or "401" in t or "authentication" in t:
        return AuthExpired("the claude login needs renewing (run `claude`, then /login, on this host)")
    return ClaudeError(f"claude exited {code}: {text[-600:]}")
