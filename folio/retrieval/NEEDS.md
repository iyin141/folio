# B3b retrieval: dependencies (pinned)

Not yet in pyproject.toml; the orchestrator moves them at merge. Suggested optional group `retrieval`
(on top of the `ingest` group: qdrant-client, fastembed; fastembed brings onnxruntime, numpy, tokenizers):

| Package | Pin | Used by |
|---|---|---|
| `onnxruntime`, `tokenizers`, `numpy` | whatever fastembed 0.6.1 resolves (already installed with `ingest`) | `rerank.OnnxCrossEncoder`, `raptor`, `galaxy_build` (lazy imports) |
| `umap-learn` | `==0.5.7` | `galaxy_build --reducer umap` only (lazy; heavy: numba, scikit-learn). `--reducer pca` needs nothing. |

No torch, no sentence-transformers: the cross-encoders run as ONNX (int8) through onnxruntime.
No scikit-learn: RAPTOR clustering is numpy k-means (see `raptor.py`).

Models (ranged downloads, then `HF_HUB_OFFLINE=1`):
`python -m folio.retrieval.rerank fetch minilm MODELS_DIR` (Xenova/ms-marco-MiniLM-L-6-v2, ~23 MB int8) and
`... fetch bge-m3 MODELS_DIR` (onnx-community/bge-reranker-v2-m3-ONNX, ~570 MB int8).

Runtime env: `QDRANT_URL`, `FOLIO_INGEST_DIR`, `FOLIO_MODEL_CACHE`, `HF_HUB_OFFLINE`, `FOLIO_RERANK_MODEL`
(minilm | bge-m3 | fake | dir), `FOLIO_RERANK_DIR`, `FOLIO_RAPTOR_DIR`, `FOLIO_GALAXY_FILE` (default data/galaxy.json).
