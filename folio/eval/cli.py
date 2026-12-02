"""python -m folio.eval.cli --method two-stage --dataset narrativeqa --budget 4k --limit 200 --reader --reader-name claude

--method / --dataset take a comma list or `all`; every (method, dataset, budget) is one run.
--budget all runs 2k, 4k and 8k (retrieval metrics at each; the reader only ever runs at 4k, capped at 200 questions).
Retrievers: fake-* names need nothing; any other method name is served by the real retrievers
(folio.retrieval.factory + pipeline.register_methods; --retriever qdrant uses B1's single-stage QdrantRetriever for
bm25/dense/hybrid). They load lazily, on the first non-dry run. Readers: `fake`, or `claude` / `ollama`
(importing folio.reader registers them). Store: DATABASE_URL set -> Postgres, else JSON files (--results-dir).
--dry-run prints the plan and the expected reader calls and loads nothing.
Data comes from --data-dir (default data/eval): narrativeqa_test.jsonl / quality_dev.jsonl.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path

from .datasets import LOADERS
from .registry import METHODS, READERS, RETRIEVERS, get_method, get_reader, get_retriever
from .runner import READER_BUDGET, READER_CAP, run_eval
from .store import JsonFileStore
from .tracing import trace_event

FILES = {"narrativeqa": "narrativeqa_test.jsonl", "quality": "quality_dev.jsonl"}


def _names(arg: str, universe) -> list[str]:
    return list(universe) if arg == "all" else [x for x in arg.split(",") if x]


def wire_real(retriever: str = "twostage") -> None:
    """Register the real retrievers (lazy: loads qdrant, fastembed and the reranker only when called)."""
    if retriever == "qdrant":
        from folio.ingest.deps import get_retriever as ingest_retriever
        from folio.ingest.search import register_with_eval
        r = ingest_retriever()
        register_with_eval(r.client, r.emb)
        return
    from folio.retrieval.factory import build_retriever
    from folio.retrieval.pipeline import register_methods
    register_methods(build_retriever())


def plan(methods, datasets, budgets, reader: bool, cap: int, data_dir: Path) -> tuple[list[str], int]:
    lines, calls = [], 0
    for ds in datasets:
        p = data_dir / FILES[ds]
        n = sum(1 for line in p.open(encoding="utf-8") if line.strip()) if p.is_file() else None
        for m in methods:
            for b in budgets:
                rc = min(cap, READER_CAP, n if n is not None else cap) if reader and b == READER_BUDGET else 0
                calls += rc
                lines.append(f"  {m:<16} {ds:<12} {b:<3} questions={'?' if n is None else n:<6} reader_calls={rc}")
    return lines, calls


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="folio.eval.cli")
    ap.add_argument("--method", required=True, help="name, comma list, or all")
    ap.add_argument("--dataset", required=True, help=f"{', '.join(sorted(LOADERS))}, comma list, or all")
    ap.add_argument("--budget", default="4k", choices=["2k", "4k", "8k", "all"])
    ap.add_argument("--limit", type=int, default=None, help="sample N questions (deterministic); default all")
    ap.add_argument("--reader", action=argparse.BooleanOptionalAction, default=False)
    ap.add_argument("--reader-name", default="fake", help="fake | claude | ollama")
    ap.add_argument("--reader-cap", type=int, default=READER_CAP, help=f"max reader questions (hard cap {READER_CAP})")
    ap.add_argument("--retriever", default="twostage", choices=["twostage", "qdrant"])
    ap.add_argument("--deep-recall", action=argparse.BooleanOptionalAction, default=True,
                    help="second untrimmed top-50 retrieval per question for recall@20/@50 (about 2x retrieval time)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--resamples", type=int, default=1000)
    ap.add_argument("--data-dir", default="data/eval")
    ap.add_argument("--results-dir", default=None, help="force JSON files here even when DATABASE_URL is set")
    ap.add_argument("--run-id", default=None)
    ap.add_argument("--dry-run", action="store_true", help="print the plan, load no models, run nothing")
    a = ap.parse_args(argv)

    methods, datasets = _names(a.method, METHODS), _names(a.dataset, LOADERS)
    for d in datasets:
        if d not in LOADERS:
            ap.error(f"unknown dataset {d!r}; choose from {sorted(LOADERS)}")
    budgets = ["2k", "4k", "8k"] if a.budget == "all" else [a.budget]
    if os.environ.get("FOLIO_RERANK_MODEL") == "claude" and (a.limit is None or a.limit > READER_CAP):
        a.limit = READER_CAP          # every reranked question is one Claude call: same cap as the reader
        print(f"FOLIO_RERANK_MODEL=claude: questions capped at {READER_CAP} per run")
    if a.dry_run:
        lines, calls = plan(methods, datasets, budgets, a.reader, a.reader_cap, Path(a.data_dir))
        print(f"{len(lines)} runs ({len(methods)} methods x {len(datasets)} datasets x {len(budgets)} budgets), "
              f"reader={a.reader_name if a.reader else 'off'}, cap {min(a.reader_cap, READER_CAP)} per run at {READER_BUDGET}")
        print("\n".join(lines))
        print(f"expected reader calls: {calls}")
        return 0

    if a.reader and a.reader_name not in READERS:
        import folio.reader  # noqa: F401  registers "claude" and "ollama"
    if any(m not in RETRIEVERS for m in methods):
        wire_real(a.retriever)
    from .store_pg import default_store
    store = JsonFileStore(a.results_dir) if a.results_dir else default_store()
    reader = get_reader(a.reader_name) if a.reader else None
    for ds in datasets:
        questions = LOADERS[ds](Path(a.data_dir))
        for m in methods:
            method, retriever = get_method(m), get_retriever(m, questions)
            for budget in budgets:
                run = run_eval(retriever=retriever, reader=reader, method=method, dataset=ds, questions=questions,
                               budget=budget, limit=a.limit, seed=a.seed, reader_cap=a.reader_cap,
                               resamples=a.resamples, reader_name=a.reader_name if a.reader else None, deep_recall=a.deep_recall,
                               book_id_for=lambda gid: gid,      # Book.id IS the Gutenberg id
                               run_id=a.run_id if a.run_id and len(methods) * len(datasets) * len(budgets) == 1 else None)
                store.save_run(run)
                trace_event("eval_run", metadata={"run_id": run.id, "method": run.method, "dataset": run.dataset})
                print(f"{run.id}: n={run.n_questions} reader_n={run.n_reader} "
                      f"route@1={run.metrics['route@1']['mean']} recall={run.metrics['recall_proxy@10']['mean']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
