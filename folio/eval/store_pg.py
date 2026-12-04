"""RunStore on B0's eval_runs / eval_results tables (same three methods as JsonFileStore).

Mapping (no schema change): the string run id and the RunSummary fields the tables have no column for live in
eval_runs.method_config as {"config": MethodConfig dump, "run": {id, method, budget, created_at, seed, limit,
reader, n_reader}}; QResult fields without a column live in eval_results.gold / prediction / metrics."""
from __future__ import annotations

import os
from datetime import datetime, timezone
from functools import lru_cache

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from folio.db.models import EvalResult, EvalRun

from .store import JsonFileStore, QResult, RunRecord, RunStore, RunSummary

_RUN_KEYS = ("id", "method", "budget", "created_at", "seed", "limit", "reader", "n_reader")
_GOLD = ("question", "gold_gutenberg_id", "routing_eligible")
_METRICS = ("route_at1", "route_at5", "recall", "f1", "rouge_l", "meteor", "correct", "cost_usd_equiv",
            "recall_at", "timings_ms", "evidence")


def _summary(r: EvalRun) -> RunSummary:
    meta = r.method_config["run"]
    return RunSummary(**meta, dataset=r.dataset, n_questions=r.n_questions, config=r.method_config["config"],
                      metrics=r.metrics)


def _row(q: QResult, run_pk: int) -> EvalResult:
    pred = {"answer": q.answer, "choice": q.choice} if q.answer is not None else None
    return EvalResult(run_id=run_pk, question_id=q.qid, gold={k: getattr(q, k) for k in _GOLD}, prediction=pred,
                      metrics={k: getattr(q, k) for k in _METRICS}, routed_book_ids=q.routed_gids,
                      evidence_ids=q.evidence_ids, latency_ms=q.latency_ms, tokens_in=q.tokens_in,
                      tokens_out=q.tokens_out, failure_label=q.label)


def _qresult(r: EvalResult) -> QResult:
    p = r.prediction or {}
    return QResult(qid=r.question_id, **r.gold, **r.metrics, routed_gids=r.routed_book_ids,
                   answer=p.get("answer"), choice=p.get("choice"), latency_ms=r.latency_ms or 0.0,
                   tokens_in=r.tokens_in, tokens_out=r.tokens_out, evidence_ids=r.evidence_ids, label=r.failure_label)


class DbRunStore:
    def __init__(self, sessions: sessionmaker[Session]):
        self.S = sessions

    def _pk(self, s: Session, run_id: str) -> int | None:
        # ponytail: scan of (id, method_config); fine for hundreds of runs, add an indexed run_key column beyond that
        for pk, cfg in s.execute(select(EvalRun.id, EvalRun.method_config)):
            if cfg["run"]["id"] == run_id:
                return pk
        return None

    def save_run(self, run: RunRecord) -> str:
        with self.S.begin() as s:
            old = self._pk(s, run.id)
            if old is not None:                       # re-saving an id replaces it, like the JSON store
                s.execute(delete(EvalResult).where(EvalResult.run_id == old))
                s.execute(delete(EvalRun).where(EvalRun.id == old))
            created = datetime.fromisoformat(run.created_at)
            row = EvalRun(method_config={"config": run.config, "run": {k: getattr(run, k) for k in _RUN_KEYS}},
                          dataset=run.dataset, n_questions=run.n_questions, metrics=run.metrics,
                          created_at=created if created.tzinfo else created.replace(tzinfo=timezone.utc))
            s.add(row)
            s.flush()
            s.add_all(_row(q, row.id) for q in run.results)
        return run.id

    def list_runs(self) -> list[RunSummary]:
        with self.S() as s:
            runs = [_summary(r) for r in s.scalars(select(EvalRun))]
        return sorted(runs, key=lambda r: (r.created_at, r.id), reverse=True)

    def get_run(self, run_id: str, max_results: int | None = None) -> RunRecord | None:
        with self.S() as s:
            pk = self._pk(s, run_id)
            if pk is None:
                return None
            q = select(EvalResult).where(EvalResult.run_id == pk).order_by(EvalResult.id)
            rows = s.scalars(q if max_results is None else q.limit(max_results)).all()
            return RunRecord(**_summary(s.get(EvalRun, pk)).model_dump(), results=[_qresult(r) for r in rows])


@lru_cache
def _db_store(url: str) -> DbRunStore:
    from folio.db.session import session_factory
    return DbRunStore(session_factory(url))


def default_store() -> RunStore:
    """DATABASE_URL set -> DbRunStore; otherwise JSON files under FOLIO_EVAL_DIR (or the default results dir).
    Also the FastAPI dependency for /eval: app.dependency_overrides[eval_router.get_store] = default_store."""
    if url := os.getenv("DATABASE_URL"):
        return _db_store(url)
    return JsonFileStore(os.getenv("FOLIO_EVAL_DIR") or JsonFileStore().root)
