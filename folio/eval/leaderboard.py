"""Plan 03 headline table: methods x columns with 95% CIs, from stored runs.

    python -m folio.eval.leaderboard [--results-dir D] [--budget 4k] [--md out.md] [--json out.json]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .registry import ABLATIONS, METHODS
from .store import JsonFileStore, RunRecord, RunSummary, RunStore
from .store_pg import default_store

# (column title, dataset the number comes from, metric key, kind, source) ; source: "retr" = the full-set retrieval
# run, "reader" = the reader run (see build_leaderboard)
COLUMNS = [
    ("Book routing @1", "narrativeqa", "route@1", "ci", "retr"),
    ("Book routing @5", "narrativeqa", "route@5", "ci", "retr"),
    ("Passage recall proxy @10", "narrativeqa", "recall_proxy@10", "ci", "retr"),
    ("NarrativeQA F1", "narrativeqa", "f1", "ci", "reader"),
    ("NarrativeQA ROUGE-L", "narrativeqa", "rouge_l", "ci", "reader"),
    ("NarrativeQA METEOR (exact)", "narrativeqa", "meteor", "ci", "reader"),
    ("QuALITY acc.", "quality", "accuracy", "ci", "reader"),
    ("p50 latency (ms)", "narrativeqa", "latency_ms", "p50", "reader"),
    ("$ per 1k questions (equiv.)", "narrativeqa", "per_1k", "cost_usd_equiv", "reader"),
]
N_COLUMN = "n (retrieval / reader)"


RECALL_KS = (1, 3, 5, 10, 20, 50)
MAX_SAMPLES = 500
# UI stage -> retriever timings_ms keys; any other key (embed_query, passages, raptor, trim, legs) counts as retrieval.
STAGE_KEYS = {"routing": ("route",), "rerank": ("rerank",), "reader": ("reader",)}


def stage_samples(run: RunRecord) -> dict[str, list[float]]:
    """Per-question latency per stage from `QResult.timings_ms` (empty dict when the runner did not record it)."""
    out: dict[str, list[float]] = {s: [] for s in ("routing", "retrieval", "rerank", "reader")}
    for r in run.results:
        t = getattr(r, "timings_ms", None)
        if not t:
            continue
        got = dict.fromkeys(out, 0.0)
        for k, v in t.items():
            if k == "total":
                continue
            stage = next((s for s, keys in STAGE_KEYS.items() if k in keys), "retrieval")
            got[stage] += float(v)
        for s, v in got.items():
            out[s].append(round(v, 1))
    return {s: v[:MAX_SAMPLES] for s, v in out.items() if v}


def _cell(run: RunSummary | None, metric: str, kind: str):
    if run is None:
        return None
    m = run.metrics.get(metric)
    if not m:
        return None
    if kind == "ci":
        return None if m.get("mean") is None else {"mean": m["mean"], "lo": m["lo"], "hi": m["hi"], "n": m["n"]}
    v = m.get(kind)
    return None if v is None else {"mean": v, **({"n": m["n"]} if "n" in m else {})}


def _sources(runs: list[RunSummary], budget: str) -> dict[tuple[str, str], dict[str, RunSummary]]:
    """Per (method, dataset) at `budget`: "reader" = newest run that called the reader (n_reader > 0), "retr" = newest
    retrieval-only run, else the reader run itself. So a 200-question reader run never replaces the full-set retrieval run."""
    out: dict[tuple[str, str], dict[str, RunSummary]] = {}
    for r in sorted(runs, key=lambda r: (r.created_at, r.id)):
        if r.budget == budget:
            d = out.setdefault((r.method, r.dataset), {})
            d["reader" if r.n_reader else "retr"] = r
    for d in out.values():
        d.setdefault("retr", d.get("reader"))
    return out


def build_leaderboard(runs: list[RunSummary], budget: str = "4k", get_run=None) -> dict:
    """One row per method at `budget`, merging the newest retrieval-only run and the newest reader run of each
    (method, dataset): retrieval columns (routing, recall) from the retrieval run, reader columns (F1, ROUGE-L, METEOR,
    accuracy, cost, and p50 latency since it includes the reader) from the reader run, each cell with its own n. Latency
    and cost fall back to the QuALITY runs. Rows carry `n` (questions per dataset: retrieval run / reader calls),
    `recall_curve` (k -> recall proxy) and, when `get_run(id) -> RunRecord` is given, `stages` (stage -> latency
    samples; the reader stage comes from the reader run). Optional parts are omitted when not recorded."""
    src = _sources(runs, budget)
    order = {n: i for i, n in enumerate([*METHODS, *ABLATIONS])}
    methods = sorted({m for m, _ in src}, key=lambda m: (order.get(m, len(order)), m))
    rows = []
    for m in methods:
        cells = {}
        for title, ds, key, kind, which in COLUMNS:
            def pick(d):    # latency / cost: the reader run, else the retrieval run
                return d.get(which) or (d.get("retr") if kind != "ci" else None)
            cell = _cell(pick(src.get((m, ds), {})), key, kind)
            if cell is None and kind != "ci":
                cell = _cell(pick(src.get((m, "quality"), {})), key, kind)
            cells[title] = cell
        row = {"method": m, "cells": cells,
               "runs": {ds: src[(m, ds)]["retr"].id for ds in ("narrativeqa", "quality") if (m, ds) in src},
               "reader_runs": {ds: src[(m, ds)]["reader"].id for ds in ("narrativeqa", "quality")
                               if src.get((m, ds), {}).get("reader")},
               "n": {ds: {"retrieval": src[(m, ds)]["retr"].n_questions,
                          "reader": src[(m, ds)]["reader"].n_reader if src[(m, ds)].get("reader") else 0}
                     for ds in ("narrativeqa", "quality") if (m, ds) in src}}
        pick = src.get((m, "narrativeqa")) or src.get((m, "quality")) or {}
        base, rdr = pick.get("retr"), pick.get("reader")
        curve = {str(k): base.metrics[f"recall_proxy@{k}"]["mean"] for k in RECALL_KS
                 if base and (base.metrics.get(f"recall_proxy@{k}") or {}).get("mean") is not None}
        if curve:
            row["recall_curve"] = curve
        # only MAX_SAMPLES rows per run are used: loading all 10,557 rows made the API worker miss uvicorn's liveness check
        load = (lambda i: get_run(i, max_results=MAX_SAMPLES)) if get_run else (lambda i: None)
        base_run = load(base.id) if base else None
        stages = stage_samples(base_run) if base_run else {}
        if rdr and rdr is not base and (rdr_run := load(rdr.id)):
            if reader := stage_samples(rdr_run).get("reader"):
                stages["reader"] = reader
        if stages:
            row["stages"] = stages
        rows.append(row)
    return {"budget": budget, "columns": [c[0] for c in COLUMNS], "rows": rows}


def _fmt(title: str, cell) -> str:
    if cell is None:
        return "n/a"
    if "latency" in title:
        return f"{cell['mean']:.0f}"
    if title.startswith("$"):
        return f"${cell['mean']:.2f}"
    return f"{cell['mean']:.3f} ({cell['lo']:.3f}-{cell['hi']:.3f})"


def _n(row: dict) -> str:
    return "; ".join(f"{ds[:3].upper() if ds == 'quality' else 'NQA'} {v['retrieval']} / {v['reader']}"
                     for ds, v in row.get("n", {}).items()) or "n/a"


def render_markdown(lb: dict) -> str:
    cols = lb["columns"] + [N_COLUMN]
    out = [f"Budget {lb['budget']}. Cells: mean (95% bootstrap CI). Recall is a proxy (a reference answer "
           "appears in retrieved text), not gold-passage recall. Retrieval columns come from the full-set retrieval run, reader "
           "columns from the capped reader run. Last column: questions in the retrieval run / questions the reader answered. Cost is the CLI's equivalent cost, not billed.", "",
           "| Method | " + " | ".join(cols) + " |", "|---|" + "---|" * len(cols)]
    for r in lb["rows"]:
        out.append(f"| {r['method']} | " + " | ".join([_fmt(c, r["cells"][c]) for c in lb["columns"]] + [_n(r)]) + " |")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None, store: RunStore | None = None) -> int:
    ap = argparse.ArgumentParser(prog="folio.eval.leaderboard")
    ap.add_argument("--results-dir")
    ap.add_argument("--budget", default="4k")
    ap.add_argument("--md", help="write Markdown here (default: print)")
    ap.add_argument("--json", help="write JSON for the UI here")
    a = ap.parse_args(argv)
    store = store or (JsonFileStore(a.results_dir) if a.results_dir else default_store())
    lb = build_leaderboard(store.list_runs(), a.budget)
    md = render_markdown(lb)
    if a.md:
        Path(a.md).write_text(md, encoding="utf-8")
    else:
        print(md)
    if a.json:
        Path(a.json).write_text(json.dumps(lb, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
