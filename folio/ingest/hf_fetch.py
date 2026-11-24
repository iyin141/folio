"""Download Hugging Face model repos with ranged, resumable, per-chunk-retry GETs into a fastembed/HF cache layout
(models--org--name/snapshots/<sha>/...), because huggingface_hub stalls on this network. Afterwards run with
HF_HUB_OFFLINE=1 and FastEmbedEmbedder(cache_dir=..., local_files_only=True).

    python -m folio.ingest.hf_fetch CACHE_DIR Qdrant/bge-small-en-v1.5-onnx-q Qdrant/bm25
"""
from __future__ import annotations

import sys
from pathlib import Path

import httpx

from .gutenberg import Downloader

HF = "https://huggingface.co"
SKIP = (".md", ".gitattributes", ".png", ".jpg")


def fetch_repo(cache_dir, repo: str, dl: Downloader | None = None, api: httpx.Client | None = None) -> Path:
    dl = dl or Downloader(min_interval=0.2, chunk=4 * 1024 * 1024)
    info = (api or dl.client).get(f"{HF}/api/models/{repo}", follow_redirects=True).raise_for_status().json()
    rev = info["sha"]
    base = Path(cache_dir) / f"models--{repo.replace('/', '--')}"
    snap = base / "snapshots" / rev
    for f in info["siblings"]:
        name = f["rfilename"]
        if name.endswith(SKIP):
            continue
        dest = snap / name
        if not dest.exists():
            dl.fetch(f"{HF}/{repo}/resolve/{rev}/{name}", dest)
    (base / "refs").mkdir(parents=True, exist_ok=True)
    (base / "refs" / "main").write_text(rev)
    return snap


if __name__ == "__main__":
    for r in sys.argv[2:]:
        print(fetch_repo(sys.argv[1], r))
