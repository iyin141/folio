"""Precompute the /galaxy coordinates: 2D projection of the `books` dense vectors -> JSON the router serves.

    python -m folio.retrieval.galaxy_build --out data/galaxy.json [--qdrant-url URL | --ingest-dir data/ingest] [--reducer umap|pca]

umap-learn is an optional heavy dependency imported lazily; `pca` (numpy SVD) needs nothing extra."""
from __future__ import annotations

import json
from pathlib import Path

from folio.ingest.index import DENSE

from .routing import BOOKS


def project(vectors, reducer: str = "umap", seed: int = 0) -> list[list[float]]:
    import numpy as np
    x = np.asarray(vectors, dtype=float)
    if len(x) < 3:
        return np.c_[np.arange(len(x)), np.zeros(len(x))].tolist()
    if reducer == "umap":
        import umap
        return umap.UMAP(n_components=2, metric="cosine", random_state=seed,
                         n_neighbors=min(15, len(x) - 1)).fit_transform(x).tolist()
    x = x - x.mean(0)
    return (x @ np.linalg.svd(x, full_matrices=False)[2][:2].T).tolist()


def benchmark_code(payload: dict) -> int:
    kind = payload.get("benchmark")
    return {"narrativeqa": 1, "quality": 2}.get(kind, 1 if kind is None and payload.get("is_benchmark") else 0)


def build_galaxy(client, reducer: str = "umap", name: str = BOOKS) -> dict:
    rows, off = [], None
    while True:
        pts, off = client.scroll(name, limit=256, offset=off, with_payload=True, with_vectors=[DENSE])
        rows += pts
        if off is None:
            break
    rows.sort(key=lambda p: p.id)
    xy = project([p.vector[DENSE] for p in rows], reducer) if rows else []
    subjects: list[str] = []
    points = []
    for p, c in zip(rows, xy):
        subj = (p.payload.get("subjects") or ["Other"])[0]
        if subj not in subjects:
            subjects.append(subj)
        # b: 0 plain, 1 NarrativeQA book, 2 QuALITY book (payload `benchmark`; older payloads with only is_benchmark = 1)
        points.append({"id": p.id, "x": round(c[0], 5), "y": round(c[1], 5), "s": subjects.index(subj),
                       "b": benchmark_code(p.payload),
                       "t": p.payload.get("title") or "", "a": p.payload.get("author") or ""})
    return {"subjects": subjects, "points": points}

if __name__ == "__main__":
    import argparse

    from folio.ingest.index import make_client
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--qdrant-url")
    ap.add_argument("--ingest-dir", default="data/ingest")
    ap.add_argument("--reducer", default="umap", choices=["umap", "pca"])
    a = ap.parse_args()
    cl = make_client(url=a.qdrant_url, path=None if a.qdrant_url else f"{a.ingest_dir}/qdrant")
    data = build_galaxy(cl, a.reducer)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(data), encoding="utf-8")
    print(len(data["points"]), "books ->", a.out)
