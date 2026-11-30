"""RAPTOR ablation: an offline summary tree over one book's chunks, searched as a collapsed tree (leaves + summaries
compete in one ranking).

Clustering: k-means on the dense chunk vectors (numpy, k-means++ seeded), not UMAP + GMM. Documented simplification:
no soft assignment, no scikit-learn/umap dependency; swap `cluster()` for a GMM if the ablation proves worth it.
Summaries come through an injected Summarizer; the real one (ClaudeSummarizer) spends subscription calls, so it has a
hard call cap and `estimate_cost` says what a run costs BEFORE it starts. Nothing here runs a real summariser.
Leaves are not stored: they already live in the Qdrant `chunks` collection. A tree holds summary nodes only.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel

from folio.contracts import Chunk

SUMMARY_BASE = 1_000_000          # summary node n gets chunk_idx SUMMARY_BASE + n, chapter_idx -level


class Summarizer(Protocol):
    def summarize(self, texts: list[str]) -> str: ...


class FakeSummarizer:
    """First words of each member joined: deterministic, keeps member vocabulary so tests can retrieve it."""

    def __init__(self, words_each: int = 12):
        self.n, self.calls = words_each, 0

    def summarize(self, texts):
        self.calls += 1
        return " ".join(" ".join(t.split()[:self.n]) for t in texts)


class CapExceeded(RuntimeError):
    pass


class ClaudeSummarizer:
    """Claude headless via folio.reader.claude_headless. max_calls is a hard stop (user cost). DEFERRED-VM."""
    SYSTEM = "Summarise the passages as one faithful paragraph of at most 150 words. Use only the given text."
    SCHEMA = {"type": "object", "properties": {"summary": {"type": "string"}}, "required": ["summary"]}

    def __init__(self, max_calls: int, runner=None, model: str = "claude-haiku-5-5", max_chars_each: int = 3000):
        from folio.reader.claude_headless import ClaudeRunner
        self.max_calls, self.calls, self.model, self.max_chars = max_calls, 0, model, max_chars_each
        self.runner = runner or ClaudeRunner(model=model)

    def summarize(self, texts):
        if self.calls >= self.max_calls:
            raise CapExceeded(f"summariser cap of {self.max_calls} calls reached")
        self.calls += 1
        body = "\n\n".join(f"[{i + 1}] {t[:self.max_chars]}" for i, t in enumerate(texts))
        return self.runner.run_json(body, self.SYSTEM, self.SCHEMA, self.model).output["summary"]


class RaptorNode(BaseModel):
    level: int                       # 1 = summary of chunks, 2 = summary of level-1 nodes, ...
    idx: int                         # unique within the tree
    text: str
    start_char: int
    end_char: int
    children: list[int]              # level 1: chunk_idx values; higher: node idx values of the level below
    vector: list[float]


class RaptorTree(BaseModel):
    book_id: int
    nodes: list[RaptorNode]


class TreeStore(Protocol):
    def save(self, tree: RaptorTree) -> None: ...
    def load(self, book_id: int) -> RaptorTree | None: ...


class MemoryTreeStore:
    def __init__(self):
        self.d: dict[int, RaptorTree] = {}

    def save(self, tree):
        self.d[tree.book_id] = tree

    def load(self, book_id):
        return self.d.get(book_id)


class JsonTreeStore:
    """One JSON file per book. A Postgres-backed store implements the same two methods."""

    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def save(self, tree):
        (self.root / f"{tree.book_id}.json").write_text(tree.model_dump_json(), encoding="utf-8")

    def load(self, book_id):
        p = self.root / f"{book_id}.json"
        return RaptorTree.model_validate_json(p.read_text("utf-8")) if p.exists() else None


def cluster(vectors, k: int, seed: int = 0, iters: int = 25) -> list[int]:
    """k-means labels (numpy). Deterministic for a seed; the caller ignores empty clusters."""
    import numpy as np
    x = np.asarray(vectors, dtype=float)
    n = len(x)
    if k <= 1:
        return [0] * n
    if n <= k:
        return list(range(n))
    rng = np.random.default_rng(seed)
    cent = [x[rng.integers(n)]]
    for _ in range(k - 1):                               # k-means++ seeding
        d2 = np.min([((x - c) ** 2).sum(1) for c in cent], axis=0)
        cent.append(x[rng.choice(n, p=d2 / d2.sum())] if d2.sum() > 0 else x[rng.integers(n)])
    cent = np.array(cent)
    lab = np.full(n, -1)
    for _ in range(iters):
        new = ((x[:, None, :] - cent[None]) ** 2).sum(2).argmin(1)
        if (new == lab).all():
            break
        lab = new
        for j in range(k):
            if (lab == j).any():
                cent[j] = x[lab == j].mean(0)
    return lab.tolist()


def build_tree(book_id: int, chunks: list[Chunk], emb, summarizer: Summarizer, cluster_size: int = 8,
               max_levels: int = 3, seed: int = 0) -> RaptorTree:
    """Each level clusters the level below (k = ceil(n / cluster_size)) and summarises each cluster; stops when one
    node is left or max_levels is reached."""
    members = [(c.chunk_idx, c.text, c.start_char, c.end_char, v)
               for c, v in zip(chunks, emb.dense([c.text for c in chunks]))]
    nodes: list[RaptorNode] = []
    for level in range(1, max_levels + 1):
        if len(members) < 2:
            break
        labels = cluster([m[4] for m in members], math.ceil(len(members) / cluster_size), seed)
        new: list[RaptorNode] = []
        for lab in sorted(set(labels)):
            grp = sorted((m for m, lb in zip(members, labels) if lb == lab), key=lambda m: m[2])
            new.append(RaptorNode(
                level=level, idx=len(nodes) + len(new), text=summarizer.summarize([m[1] for m in grp]),
                start_char=min(m[2] for m in grp), end_char=max(m[3] for m in grp),
                children=[m[0] for m in grp], vector=[]))
        for node, v in zip(new, emb.dense([n.text for n in new])):
            node.vector = v
        nodes += new
        if len(new) == 1:
            break
        members = [(n.idx, n.text, n.start_char, n.end_char, n.vector) for n in new]
    return RaptorTree(book_id=book_id, nodes=nodes)


def estimate_cost(chunks_per_book: list[int], cluster_size: int = 8, max_levels: int = 3, tokens_per_chunk: int = 400,
                  tokens_per_summary: int = 150, usd_per_mtok_in: float | None = None,
                  usd_per_mtok_out: float | None = None) -> dict:
    """Summariser calls and tokens for a build (an upper bound: clusters are assumed full). USD only if prices given."""
    calls = tin = tout = 0
    for n in chunks_per_book:
        per_member = tokens_per_chunk
        for _ in range(max_levels):
            if n < 2:
                break
            k = math.ceil(n / cluster_size)
            calls += k
            tin += n * per_member
            tout += k * tokens_per_summary
            n, per_member = k, tokens_per_summary
            if k == 1:
                break
    out = {"books": len(chunks_per_book), "calls": calls, "tokens_in": tin, "tokens_out": tout}
    if usd_per_mtok_in is not None and usd_per_mtok_out is not None:
        out["usd_equiv"] = round(tin / 1e6 * usd_per_mtok_in + tout / 1e6 * usd_per_mtok_out, 2)
    return out


def collapsed_search(nodes: list[RaptorNode], qvec: list[float], top: int) -> list[tuple[RaptorNode, float]]:
    """Cosine of the query against every summary node; the caller merges these with leaf hits (collapsed tree)."""
    import numpy as np
    if not nodes:
        return []
    m = np.array([n.vector for n in nodes])
    q = np.asarray(qvec)
    sims = (m @ q) / np.maximum(np.linalg.norm(m, axis=1) * np.linalg.norm(q), 1e-12)
    return [(nodes[i], float(sims[i])) for i in np.argsort(-sims)[:top]]


def node_chunk(book_id: int, n: RaptorNode) -> Chunk:
    return Chunk(book_id=book_id, chapter_idx=-n.level, chunk_idx=SUMMARY_BASE + n.idx, start_char=n.start_char,
                 end_char=n.end_char, text=n.text)


def build_book_tree(client, emb, store: TreeStore, summarizer: Summarizer, book_id: int, **kw) -> RaptorTree:
    """Read one book's chunks back from Qdrant (reading order), build and cache its tree. DEFERRED-VM at scale."""
    from qdrant_client import models as m

    from folio.ingest.index import COLLECTION
    flt = m.Filter(must=[m.FieldCondition(key="book_id", match=m.MatchValue(value=book_id))])
    chunks, off = [], None
    while True:
        pts, off = client.scroll(COLLECTION, scroll_filter=flt, limit=256, offset=off, with_payload=True)
        chunks += [Chunk(**p.payload) for p in pts]
        if off is None:
            break
    chunks.sort(key=lambda c: c.chunk_idx)
    tree = build_tree(book_id, chunks, emb, summarizer, **kw)
    store.save(tree)
    return tree
