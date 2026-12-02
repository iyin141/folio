"""python -m folio.ingest.cli --n 500 [--required-ids FILE] [--eval-cache DIR] [--downloads FILE] [--smoke]"""
from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path

from . import gutenberg as g
from .embed import make_embedder
from .index import make_client
from .pipeline import ingest_many
from .deps import make_repo

SMOKE_N, SMOKE_MAX_BYTES = 30, 600_000


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="folio.ingest.cli")
    ap.add_argument("--n", type=int, default=500, help="English top-N by downloads, in addition to required ids")
    ap.add_argument("--required-ids", help="file of Gutenberg ids (any text, digits are read)")
    ap.add_argument("--eval-cache", help="dir with narrativeqa_test.jsonl / quality_dev.jsonl; adds their gold ids")
    ap.add_argument("--downloads", help="file of `id,downloads` lines for ranking")
    ap.add_argument("--root", default="data/ingest")
    ap.add_argument("--qdrant-url", help="server URL; default is an on-disk in-process store under --root/qdrant")
    ap.add_argument("--mirror", default=g.MIRROR)
    ap.add_argument("--model-cache", help="fastembed cache dir (BM25, and bge-small with --embedder fastembed; use with --offline after hf_fetch)")
    ap.add_argument("--offline", action="store_true", help="local_files_only for models")
    ap.add_argument("--embedder", choices=["api", "fastembed", "fake"], help="dense embeddings (default $FOLIO_EMBEDDINGS, else api)")
    ap.add_argument("--fake-embedder", action="store_true", help="hashing embedder, no model download (testing only)")
    ap.add_argument("--firecrawl-url", help="fetch book texts through this Firecrawl (default $FIRECRAWL_BASE_URL; unset = direct mirror)")
    ap.add_argument("--min-interval", type=float, default=1.0, help="seconds between mirror requests")
    ap.add_argument("--no-catalog", action="store_true", help="skip pg_catalog.csv (15 MB): only --required-ids, titles from headers")
    ap.add_argument("--smoke", action="store_true", help=f"<= {SMOKE_N} small books (<= {SMOKE_MAX_BYTES} bytes)")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    root = Path(a.root)
    fc = a.firecrawl_url or os.environ.get("FIRECRAWL_BASE_URL")
    dl = g.FirecrawlDownloader(fc, min_interval=a.min_interval) if fc else g.Downloader(min_interval=a.min_interval)
    catalog = {} if a.no_catalog else g.fetch_catalog(root, dl)
    required = g.read_id_file(a.required_ids) if a.required_ids else []
    if a.eval_cache:
        required += g.required_ids_from_eval_cache(a.eval_cache)
    n = min(a.n, SMOKE_N) if a.smoke else a.n
    entries = g.select_books(catalog, n, required, g.load_downloads(a.downloads) if a.downloads else None)
    print(f"selected {len(entries)} books ({len(set(required))} required)")
    emb = make_embedder("fake" if a.fake_embedder else a.embedder, cache_dir=a.model_cache, local_files_only=a.offline)
    client = make_client(url=a.qdrant_url, path=None if a.qdrant_url else str(root / "qdrant"))
    stats = ingest_many(entries, root, make_repo(str(root)), client, emb, dl, a.mirror, SMOKE_MAX_BYTES if a.smoke else None)
    print(json.dumps(stats))
    return 1 if stats["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
