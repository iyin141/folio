# B1 ingest: dependencies (pinned)

Not yet in pyproject.toml; the orchestrator moves them at merge. Suggested optional group `ingest`:

| Package | Pin | Used by |
|---|---|---|
| `qdrant-client` | `==1.14.2` | `index.py`, `search.py` (imported lazily inside functions; tests use `QdrantClient(":memory:")`) |
| `fastembed` | `==0.6.1` | `embed.FastEmbedEmbedder` only (bge-small dense + `Qdrant/bm25` sparse; lazy, never in tests). Pulls onnxruntime, numpy, tokenizers, huggingface-hub. |
| `celery` | not needed to import | `tasks.py` registers tasks only if `folio.worker` exposes `celery_app` (or `app`) |

`httpx==0.28.1` is already a core dependency (downloads). The API process imports nothing heavy: `qdrant_client`
and `fastembed` load on the first `/search` request (`folio/ingest/deps.py`).

Runtime env: `FOLIO_INGEST_DIR` (default `data/ingest`), `QDRANT_URL` (default: on-disk local store under
`FOLIO_INGEST_DIR/qdrant`), `FOLIO_MODEL_CACHE`, `HF_HUB_OFFLINE=1`.
