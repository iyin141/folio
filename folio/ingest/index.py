"""Qdrant `chunks` collection: dense (384-d cosine, int8 scalar quantization) + sparse bm25 (IDF modifier)."""
from __future__ import annotations

from folio.contracts import Chunk

from .embed import Embedder, model_name

COLLECTION = "chunks"
DENSE, SPARSE = "dense", "bm25"
BATCH = 64


def make_client(url: str | None = None, path: str | None = None):
    """url -> server; path -> local on-disk (in-process) store; neither -> in-memory."""
    from qdrant_client import QdrantClient
    return QdrantClient(url=url) if url else QdrantClient(path=path) if path else QdrantClient(":memory:")


def check_collection(client, name: str, dim: int, model: str | None = None) -> None:
    """Fail loudly when an existing collection was built by another embedding model (vector size, or the
    `emb_model` payload every point carries) instead of returning garbage neighbours."""
    if not client.collection_exists(name):
        return
    have = client.get_collection(name).config.params.vectors[DENSE].size
    if have != dim:
        raise ValueError(f"collection {name!r} has {have}-d vectors, the embedder makes {dim}-d: rebuild it")
    pts = client.scroll(name, limit=1, with_payload=["emb_model"], with_vectors=False)[0]
    got = (pts[0].payload or {}).get("emb_model") if pts else None
    if model and got and got != model:
        raise ValueError(f"collection {name!r} was embedded with {got}, the embedder is {model}: rebuild it")


def ensure_collection(client, dim: int = 384, name: str = COLLECTION, model: str | None = None) -> None:
    from qdrant_client import models as m
    if client.collection_exists(name):
        check_collection(client, name, dim, model)
        return
    client.create_collection(
        name,
        vectors_config={DENSE: m.VectorParams(size=dim, distance=m.Distance.COSINE, on_disk=False)},
        sparse_vectors_config={SPARSE: m.SparseVectorParams(modifier=m.Modifier.IDF)},
        quantization_config=m.ScalarQuantization(scalar=m.ScalarQuantizationConfig(
            type=m.ScalarType.INT8, quantile=0.99, always_ram=True)))
    client.create_payload_index(name, "book_id", m.PayloadSchemaType.INTEGER)
    ensure_owner_index(client, name)


def ensure_owner_index(client, name: str = COLLECTION) -> None:
    """Keyword index on `owner` (session uploads). Idempotent, so it also upgrades collections made before uploads."""
    from qdrant_client import models as m
    client.create_payload_index(name, "owner", m.PayloadSchemaType.KEYWORD, wait=False)   # builds in the background; waiting times out on a big collection


def point_id(chunk: Chunk) -> int:
    return chunk.book_id * 1_000_000 + chunk.chunk_idx      # books have < 1M chunks


def delete_book(client, book_id: int, name: str = COLLECTION) -> None:
    from qdrant_client import models as m
    client.delete(name, m.FilterSelector(filter=m.Filter(
        must=[m.FieldCondition(key="book_id", match=m.MatchValue(value=book_id))])), wait=True)


def count_book(client, book_id: int, name: str = COLLECTION) -> int:
    from qdrant_client import models as m
    return client.count(name, count_filter=m.Filter(
        must=[m.FieldCondition(key="book_id", match=m.MatchValue(value=book_id))]), exact=True).count


def index_chunks(client, emb: Embedder, chunks: list[Chunk], name: str = COLLECTION, batch: int = BATCH,
                 owner: str | None = None) -> int:
    """owner: a session upload's owner key, stored in the payload (shared-library points have no `owner`)."""
    from qdrant_client import models as m
    ensure_collection(client, emb.dim, name, model_name(emb))
    for i in range(0, len(chunks), batch):
        part = chunks[i:i + batch]
        texts = [c.text for c in part]
        dense, sparse = emb.dense(texts), emb.sparse(texts)
        client.upsert(name, points=[
            m.PointStruct(id=point_id(c), payload={**c.model_dump(), "emb_model": model_name(emb), **({"owner": owner} if owner else {})},
                          vector={DENSE: d, SPARSE: m.SparseVector(indices=s[0], values=s[1])})
            for c, d, s in zip(part, dense, sparse)], wait=True)
    return len(chunks)
