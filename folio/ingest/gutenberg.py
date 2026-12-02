"""Gutenberg source: official pg_catalog.csv, ranged/resumable plain-text downloads from a mirror, registry.

Never crawls gutenberg.org HTML. Catalog: https://www.gutenberg.org/cache/epub/feeds/pg_catalog.csv (the official
offline catalog). Texts: a mirror's file tree (default aleph.gutenberg.org), e.g. /1/2/3/123/123-0.txt.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import time
from collections.abc import Callable
from pathlib import Path

import httpx
from pydantic import BaseModel, Field

CATALOG_URL = "https://gutenberg.pglaf.org/cache/epub/feeds/pg_catalog.csv"   # www.gutenberg.org answers 503 to scripted clients here
MIRROR = "https://gutenberg.pglaf.org"      # official mirror, valid TLS (aleph.gutenberg.org serves a mismatched cert)
CHUNK_BYTES = 256 * 1024          # small ranged chunks: this network corrupts long transfers
UA = "folio-ingest/0.1 (research; ranged downloads, 1 req/s)"


class CatalogEntry(BaseModel):
    id: int
    title: str
    author: str | None = None
    language: str = "en"
    subjects: list[str] = Field(default_factory=list)
    issued: str | None = None


def _author(raw: str) -> str | None:
    first = (raw or "").split(";")[0].strip()
    first = re.sub(r",?\s*\(?-?\d{3,4}\??-?\d{0,4}\)?\s*$", "", first).strip(" ,")   # drop "1775-1817"
    if "," in first:
        last, _, given = first.partition(",")
        first = f"{given.strip()} {last.strip()}".strip()
    return first or None


def parse_catalog(csv_text: str) -> dict[int, CatalogEntry]:
    """Text items only (skips audio, music, images). Columns: Text#,Type,Issued,Title,Language,Authors,Subjects,..."""
    out: dict[int, CatalogEntry] = {}
    for row in csv.DictReader(io.StringIO(csv_text)):
        if row.get("Type") != "Text" or not (row.get("Text#") or "").isdigit():
            continue
        gid = int(row["Text#"])
        out[gid] = CatalogEntry(
            id=gid, title=" ".join((row.get("Title") or "").split()) or f"Gutenberg #{gid}",
            author=_author(row.get("Authors", "")), language=(row.get("Language") or "en").strip(),
            subjects=[s.strip() for s in (row.get("Subjects") or "").split(";") if s.strip()],
            issued=row.get("Issued") or None)
    return out


def read_id_file(path) -> list[int]:
    return [int(m) for m in re.findall(r"\d+", Path(path).read_text(encoding="utf-8"))]


def required_ids_from_eval_cache(cache_dir) -> list[int]:
    """Gutenberg ids NarrativeQA/QuALITY reference, from B2's loaders, when their caches exist."""
    from folio.eval.datasets import narrativeqa, quality
    d, ids = Path(cache_dir), set()
    for name, load in ((narrativeqa.CACHE_NAME, narrativeqa.load_narrativeqa), (quality.CACHE_NAME, quality.load_quality)):
        if (d / name).exists():
            ids |= {q.gold_gutenberg_id for q in load(d / name) if q.routing_eligible}
    return sorted(ids)


def benchmark_kinds_from_eval_cache(cache_dir) -> dict[int, str]:
    """Gutenberg id -> "narrativeqa" | "quality" for the books eval questions point at (a book in both = narrativeqa)."""
    from folio.eval.datasets import narrativeqa, quality
    d, out = Path(cache_dir), {}
    for kind, name, load in (("quality", quality.CACHE_NAME, quality.load_quality),
                             ("narrativeqa", narrativeqa.CACHE_NAME, narrativeqa.load_narrativeqa)):
        if (d / name).exists():
            out |= {q.gold_gutenberg_id: kind for q in load(d / name) if q.routing_eligible}
    return out


def load_downloads(path) -> dict[int, int]:
    """Optional popularity file: lines `id,downloads` (pg_catalog.csv has no download counts)."""
    out = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        a, _, b = line.partition(",")
        if a.strip().isdigit() and b.strip().isdigit():
            out[int(a)] = int(b)
    return out


def select_books(catalog: dict[int, CatalogEntry], n: int, required: list[int] = (),
                 downloads: dict[int, int] | None = None) -> list[CatalogEntry]:
    """Required ids first (any language, stubbed if absent from the catalog), then English top-n by download
    count. Without a downloads file the proxy is ascending id (older = more popular classics), a weak
    substitute; pass --downloads for the real ranking."""
    chosen = {i: catalog.get(i) or CatalogEntry(id=i, title=f"Gutenberg #{i}") for i in dict.fromkeys(required)}
    pool = [e for e in catalog.values() if e.language == "en" and e.id not in chosen]
    pool.sort(key=(lambda e: (-downloads.get(e.id, 0), e.id)) if downloads else (lambda e: e.id))
    for e in pool[:n]:
        chosen[e.id] = e
    return list(chosen.values())


# ---------------------------------------------------------------- downloads
class TooLarge(Exception):
    pass


def candidate_urls(gid: int, mirror: str = MIRROR) -> list[str]:
    d = "/".join(str(gid)[:-1]) if gid >= 10 else "0"
    base = f"{mirror.rstrip('/')}/{d}/{gid}/{gid}"
    # cache/epub carries the title/author header (used when the catalog is skipped); the tree files are the fallback
    return [f"{mirror.rstrip('/')}/cache/epub/{gid}/pg{gid}.txt", f"{base}-0.txt", f"{base}.txt", f"{base}-8.txt"]


class FirecrawlDownloader:
    """Same fetch() contract as Downloader, but through a self-hosted Firecrawl (POST /v2/scrape), the way the
    video pipeline's FirecrawlClient calls it. For a text/plain URL, Firecrawl's rawHtml is the file body unchanged.
    One whole-file request per book (no ranges): Firecrawl retries and renders server-side."""

    def __init__(self, base_url: str, client: httpx.Client | None = None, min_interval: float = 1.0,
                 sleep: Callable[[float], None] = time.sleep):
        self.base_url = base_url.rstrip("/")
        self.client = client or httpx.Client(timeout=180)
        self.min_interval, self.sleep, self._last = min_interval, sleep, 0.0

    def fetch(self, url: str, dest: Path, max_bytes: int | None = None) -> bool:
        wait = self._last + self.min_interval - time.monotonic()
        if wait > 0:
            self.sleep(wait)
        self._last = time.monotonic()
        r = self.client.post(f"{self.base_url}/v2/scrape",
                             json={"url": url, "formats": ["rawHtml"], "timeout": 150000})
        r.raise_for_status()
        data = r.json().get("data") or {}
        status = (data.get("metadata") or {}).get("statusCode")
        if status == 404:
            return False
        if status != 200 or not data.get("rawHtml"):
            raise RuntimeError(f"firecrawl {url}: status {status}")
        body = data["rawHtml"].encode("utf-8")
        if max_bytes and len(body) > max_bytes:
            raise TooLarge(url)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(body)
        return True


class Downloader:
    """Ranged, resumable, per-chunk-retry downloader with a minimum interval between requests."""

    def __init__(self, client: httpx.Client | None = None, min_interval: float = 1.0, retries: int = 5,
                 chunk: int = CHUNK_BYTES, sleep: Callable[[float], None] = time.sleep):
        self.client = client or httpx.Client(headers={"User-Agent": UA}, follow_redirects=True, timeout=60)
        self.min_interval, self.retries, self.chunk, self.sleep = min_interval, retries, chunk, sleep
        self._last = 0.0

    def _get(self, url: str, headers: dict) -> httpx.Response:
        for attempt in range(self.retries + 1):
            wait = self._last + self.min_interval - time.monotonic()
            if wait > 0:
                self.sleep(wait)
            self._last = time.monotonic()
            try:
                r = self.client.get(url, headers=headers)
            except httpx.TransportError:
                if attempt == self.retries:
                    raise
                self.sleep(2 ** attempt)
                continue
            if r.status_code in (404, 416):
                return r
            if r.status_code == 429 or r.status_code >= 500:
                if attempt == self.retries:
                    r.raise_for_status()
                self.sleep(min(60, 2 ** attempt * (5 if r.status_code == 429 else 1)))
                continue
            r.raise_for_status()
            return r
        raise RuntimeError(f"gave up on {url}")

    def fetch(self, url: str, dest: Path, max_bytes: int | None = None) -> bool:
        """Download url to dest through dest.part, resuming from its size. False on 404; TooLarge past max_bytes."""
        part = dest.with_suffix(dest.suffix + ".part")
        dest.parent.mkdir(parents=True, exist_ok=True)
        while True:
            have = part.stat().st_size if part.exists() else 0
            r = self._get(url, {"Range": f"bytes={have}-{have + self.chunk - 1}"})
            if r.status_code == 404:
                return False
            if r.status_code == 416:                        # asked past the end: complete
                if not part.exists():
                    part.write_bytes(b"")
                break
            if r.status_code == 200:                        # server ignored Range: whole body
                part.write_bytes(r.content)
                break
            with part.open("ab") as f:
                f.write(r.content)
            m = re.match(r"bytes (\d+)-(\d+)/(\d+|\*)", r.headers.get("content-range", ""))
            if max_bytes and m and m.group(3) != "*" and int(m.group(3)) > max_bytes:
                part.unlink(missing_ok=True)
                raise TooLarge(url)
            if (m and m.group(3) != "*" and int(m.group(2)) + 1 >= int(m.group(3))) or len(r.content) < self.chunk:
                break
        part.replace(dest)
        return True


class Registry:
    """Resumable record of what is fetched: JSON {id: {path, sha256, bytes, status}}."""

    def __init__(self, path):
        self.path = Path(path)
        self.items: dict[str, dict] = json.loads(self.path.read_text("utf-8")) if self.path.exists() else {}

    def get(self, gid: int) -> dict | None:
        return self.items.get(str(gid))

    def set(self, gid: int, **kw) -> None:
        self.items[str(gid)] = kw
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.items), "utf-8")
        tmp.replace(self.path)


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def fetch_book(gid: int, root: Path, reg: Registry, dl: Downloader, mirror: str = MIRROR,
               max_bytes: int | None = None) -> dict | None:
    """Fetch one book's raw text under root/raw/. Skips ids already registered ok. None if the mirror lacks it."""
    cur = reg.get(gid)
    if cur and cur["status"] == "ok" and (root / cur["path"]).exists():
        return cur
    for url in candidate_urls(gid, mirror):
        rel = f"raw/{gid}.txt"
        try:
            ok = dl.fetch(url, root / rel, max_bytes)
        except TooLarge:
            reg.set(gid, status="too_large")
            return None
        if ok:
            rec = {"status": "ok", "path": rel, "sha256": sha256_file(root / rel),
                   "bytes": (root / rel).stat().st_size, "url": url}
            reg.set(gid, **rec)
            return rec
    reg.set(gid, status="missing")
    return None


def fetch_catalog(root: Path, dl: Downloader, url: str = CATALOG_URL) -> dict[int, CatalogEntry]:
    dest = root / "pg_catalog.csv"
    if not dest.exists() and not dl.fetch(url, dest):
        raise FileNotFoundError(url)
    return parse_catalog(dest.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- download counts
# pg_catalog.csv has no counts and gutenberg.org's own top lists are HTML pages (not crawled here). Gutendex is the
# public JSON API over Project Gutenberg's metadata; its `download_count` is Gutenberg's last-30-days figure and the
# default order is most-downloaded first. Community-run, not an official Gutenberg service: it only ranks books.
GUTENDEX_URL = "https://gutendex.com/books/?languages=en"


def fetch_downloads(n: int, client: httpx.Client | None = None, url: str = GUTENDEX_URL, min_interval: float = 1.0,
                    retries: int = 10, sleep: Callable[[float], None] = time.sleep) -> dict[int, int]:
    """Top-n English books as {id: download_count}, following Gutendex's `next` links (32 per page).

    Gutendex computes an uncached page slowly (measured on the VM: 118 s, or a 503 after 58 s) and serves it in
    well under a second once cached, so a long timeout and patient retries get through."""
    client, out = client or httpx.Client(timeout=180, headers={"User-Agent": UA}), {}
    while url and len(out) < n:
        for attempt in range(retries):
            try:
                r = client.get(url)
                if r.status_code in (429, 500, 502, 503, 504):
                    raise httpx.HTTPError(f"HTTP {r.status_code}")
                r.raise_for_status()
                break
            except httpx.HTTPError:
                if attempt == retries - 1:
                    raise
                sleep(min(60, 5 * 2 ** attempt))
        page = r.json()
        for b in page["results"]:
            out[int(b["id"])] = int(b.get("download_count") or 0)
        url = page.get("next")
        sleep(min_interval)
    return dict(list(out.items())[:n])


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="folio.ingest.gutenberg",
                                 description="downloads: write an `id,downloads` file for ingest --downloads")
    ap.add_argument("cmd", choices=["downloads"])
    ap.add_argument("--n", type=int, default=6000)
    ap.add_argument("--out", default="data/downloads.csv")
    a = ap.parse_args(argv)
    d = fetch_downloads(a.n)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text("".join(f"{i},{c}\n" for i, c in d.items()), encoding="utf-8")
    print(f"wrote {len(d)} rows to {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
