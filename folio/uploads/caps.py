"""Daily counters in Redis. Fail closed: if Redis cannot be reached, no Claude call is made and no upload is taken.
Keys carry the owner key only: folio:asks:<owner>:<date>, folio:asks:global:<date>, folio:uploads:<owner>:<date>."""
from __future__ import annotations

import os
from datetime import datetime, timezone
from functools import lru_cache

from . import config

TWO_DAYS = 2 * 86400
ANON = "anon"        # requests without a session cookie share one bucket, so dropping the cookie is no way round the cap


class RateLimited(Exception):
    """The message is one plain sentence for the user."""


class Unavailable(Exception):
    """Redis is unreachable; callers fail closed."""


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


class Counters:
    def __init__(self, redis):
        self.r = redis

    def _get(self, key: str) -> int:
        try:
            return int(self.r.get(key) or 0)
        except Exception as e:  # noqa: BLE001 - any Redis failure means closed
            raise Unavailable(str(type(e).__name__)) from None

    def _take(self, keys_caps: list[tuple[str, int]]) -> None:
        """INCR every key; if one goes over its cap, undo them all and raise RateLimited."""
        done: list[str] = []
        try:
            for key, cap in keys_caps:
                n = self.r.incr(key)
                done.append(key)
                self.r.expire(key, TWO_DAYS)
                if n > cap:
                    raise RateLimited(key)
        except RateLimited:
            self._undo(done)
            raise
        except Exception as e:  # noqa: BLE001
            self._undo(done)
            raise Unavailable(str(type(e).__name__)) from None

    def _undo(self, keys: list[str]) -> None:
        for k in keys:
            try:
                self.r.decr(k)
            except Exception:  # noqa: BLE001
                pass

    # --- asks ---
    def asks_used(self, owner: str | None) -> tuple[int, int]:
        d = _today()
        return self._get(f"folio:asks:{owner or ANON}:{d}"), self._get(f"folio:asks:global:{d}")

    def asks_left(self, owner: str | None) -> int:
        try:
            mine, glob = self.asks_used(owner)
        except Unavailable:
            return 0
        return max(0, min(config.asks_per_day() - mine, config.asks_global() - glob))

    def take_ask(self, owner: str | None) -> None:
        """Count one Claude answer. Raises RateLimited (over a cap, or Redis down)."""
        d = _today()
        try:
            self._take([(f"folio:asks:{owner or ANON}:{d}", config.asks_per_day()),
                        (f"folio:asks:global:{d}", config.asks_global())])
        except RateLimited:
            raise RateLimited("Daily answer limit reached for this browser. Answers resume tomorrow (UTC).") from None
        except Unavailable:
            raise RateLimited("Answers are paused because the limit counter is unavailable. Try again shortly.") from None

    # --- uploads ---
    def uploads_today(self, owner: str) -> int:
        return self._get(f"folio:uploads:{owner}:{_today()}")

    def take_upload(self, owner: str) -> None:
        """Raises RateLimited over the daily cap, Unavailable when Redis is down."""
        try:
            self._take([(f"folio:uploads:{owner}:{_today()}", config.per_day())])
        except RateLimited:
            raise RateLimited("Daily upload limit reached. You can add more tomorrow (UTC).") from None


@lru_cache
def get_counters() -> Counters:
    import redis
    return Counters(redis.Redis.from_url(os.environ.get("REDIS_URL", "redis://localhost:6379/0"),
                                         socket_connect_timeout=2, socket_timeout=2))


class MemoryRedis:
    """In-process stand-in for the four Redis calls used here (tests). down=True makes every call raise."""

    def __init__(self):
        self.data: dict[str, int] = {}
        self.down = False

    def _check(self):
        if self.down:
            raise ConnectionError("redis is down")

    def get(self, key):
        self._check()
        return self.data.get(key)

    def incr(self, key):
        self._check()
        self.data[key] = self.data.get(key, 0) + 1
        return self.data[key]

    def decr(self, key):
        self._check()
        self.data[key] = self.data.get(key, 0) - 1
        return self.data[key]

    def expire(self, key, seconds):
        self._check()
