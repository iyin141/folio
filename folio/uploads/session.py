"""Anonymous sessions. The cookie holds a random sid; everything stored or logged uses the owner key only."""
from __future__ import annotations

import hashlib
import re
import secrets

from fastapi import Request, Response

from . import config

COOKIE = "folio_sid"
_SID = re.compile(r"^[A-Za-z0-9_-]{43}$")          # secrets.token_urlsafe(32)


def owner_key(sid: str) -> str:
    return hashlib.sha256(sid.encode()).hexdigest()[:32]


def _sid(request: Request) -> str | None:
    sid = request.cookies.get(COOKIE)
    return sid if sid and _SID.match(sid) else None


def optional_owner(request: Request) -> str | None:
    """The owner key when the browser has a session cookie, else None. Never sets a cookie (read-only routes)."""
    sid = _sid(request)
    return owner_key(sid) if sid else None


def current_owner(request: Request, response: Response) -> str:
    """The owner key; starts a session (sets the cookie) when there is none. Not usable on routes that return a
    Response object themselves, FastAPI drops headers set on the injected one."""
    sid = _sid(request)
    if sid is None:
        sid = secrets.token_urlsafe(32)
        response.set_cookie(COOKIE, sid, max_age=config.ttl_days() * 86400, httponly=True, samesite="lax", path="/",
                            secure=request.headers.get("x-forwarded-proto", "").lower() == "https")
    return owner_key(sid)
