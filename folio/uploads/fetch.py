"""Link fetcher: the self-hosted Firecrawl v2 (`POST {FIRECRAWL_BASE_URL}/v2/scrape`), the same service
folio.ingest.gutenberg.FirecrawlDownloader uses. This one asks for markdown and rawHtml and keeps the metadata,
which the downloader discards. The URL guard runs before the request and again on the final URL it reports."""
from __future__ import annotations

import json
import re

import httpx

from .extract import ExtractError, check_length, tidy
from .guard import UrlRejected, check_url

_IMG = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")


def strip_markdown_links(md: str) -> str:
    """Images dropped, links reduced to their text."""
    return _LINK.sub(r"\1", _IMG.sub("", md))


def scrape(base_url: str, url: str, max_bytes: int, client: httpx.Client | None = None, resolve=None):
    """Returns (text, title). Raises UrlRejected / ExtractError with one plain sentence."""
    kw = {"resolve": resolve} if resolve else {}
    check_url(url, **kw)
    c = client or httpx.Client(timeout=180)
    try:
        with c.stream("POST", f"{base_url.rstrip('/')}/v2/scrape",
                      json={"url": url, "formats": ["markdown", "rawHtml"], "timeout": 150000}) as r:
            if r.status_code >= 400:
                raise ExtractError("The page could not be fetched. Try again later or upload the file instead.")
            body = b""
            for part in r.iter_bytes():
                body += part
                if len(body) > 2 * max_bytes + 65536:
                    raise ExtractError("That page is too large.")
        data = (json.loads(body).get("data")) or {}
    except ExtractError:
        raise
    except httpx.HTTPError:
        raise ExtractError("The link fetcher could not be reached. Try again later.") from None
    except ValueError:
        raise ExtractError("The link fetcher returned something unreadable. Try again later.") from None
    meta = data.get("metadata") or {}
    status = meta.get("statusCode")
    if status is not None and status != 200:
        raise ExtractError(f"The page answered with status {status}, so it could not be read.")
    for final in (meta.get("sourceURL"), meta.get("url")):
        if final:
            check_url(final, **kw)           # redirected somewhere private: refuse
    ctype = (meta.get("contentType") or "").lower()
    if ctype.startswith("text/plain"):
        text = data.get("rawHtml") or ""                    # a plain-text file, unchanged
    else:
        text = tidy(strip_markdown_links(data.get("markdown") or ""))
    if len(text.encode("utf-8")) > max_bytes:
        raise ExtractError("That page is too large.")
    check_length(text)
    return text, (meta.get("title") or "").strip() or url


__all__ = ["scrape", "strip_markdown_links", "UrlRejected"]
