"use client";
import Link from "next/link";
import { useCallback, useEffect, useId, useMemo, useState } from "react";
import { askStream } from "@/lib/api";
import type { AskRequest, BookHit, Evidence, Answer, Hit } from "@/lib/types";
import Button from "./ui/Button";
import Card, { initials } from "./ui/Card";
import Chip from "./ui/Chip";
import EmptyState from "./ui/EmptyState";
import ErrorNote from "./ui/ErrorNote";
import OrbStatus, { type OrbState } from "./ui/OrbStatus";
import Panel from "./ui/Panel";
import Quote from "./ui/Quote";
import Sheet from "./ui/Sheet";

type Phase = "routing" | "retrieval" | "rerank" | "composing" | "done" | "error";
interface Trace {
  phase: Phase; books: BookHit[]; chosen: number[]; hits: Hit[]; reranked: Hit[]; text: string;
  answer: Answer | null; evidence: Evidence[]; error: string | null; limited: boolean;
  ms: Partial<Record<"routing" | "retrieval" | "rerank" | "total", number>>;   // elapsed since the request, measured in the browser
}
const INIT: Trace = { phase: "routing", books: [], chosen: [], hits: [], reranked: [], text: "", answer: null, evidence: [], error: null, limited: false, ms: {} };

// orb states: searching = routing, connecting = retrieving, solving = reranking, composing = answer
const ORB: Record<Phase, OrbState> = { routing: "searching", retrieval: "connecting", rerank: "solving", composing: "composing", done: "breathing", error: "breathing" };
const key = (h: Hit) => `${h.chunk.book_id}:${h.chunk.start_char}`;
const clean = (s: string) => s.replace(/^CHAPTER[^\n]*\n+/, "");
const secs = (ms: number) => `${(ms / 1000).toFixed(1)} s`;

export default function AskRun({ req, label }: { req: AskRequest; label?: string }) {
  const [t, setT] = useState<Trace>(INIT);
  const [openEv, setOpenEv] = useState<string | null>(null);
  const [hover, setHover] = useState<string | null>(null);
  const [collapsed, setCollapsed] = useState(false);   // only has an effect on phones (CSS)
  const [copied, setCopied] = useState<"" | "ok" | "fail">("");
  const traceId = useId();

  useEffect(() => {
    setT(INIT);
    setOpenEv(null);
    setCollapsed(false);
    const ac = new AbortController();
    const t0 = performance.now();
    const at = () => Math.round(performance.now() - t0);
    (async () => {
      try {
        for await (const ev of askStream(req, ac.signal)) {
          setT((p) => {
            switch (ev.event) {
              case "routing": return { ...p, books: ev.books, chosen: ev.chosen, phase: "retrieval", ms: { ...p.ms, routing: at() } };
              case "retrieval": return { ...p, hits: ev.hits, phase: "rerank", ms: { ...p.ms, retrieval: at() } };
              case "rerank": return { ...p, reranked: ev.hits, phase: "composing", ms: { ...p.ms, rerank: at() } };
              case "token": return { ...p, text: p.text + ev.text, phase: "composing" };
              case "citations": return { ...p, answer: ev.answer, evidence: ev.evidence, phase: "done", ms: { ...p.ms, total: at() } };
              case "error": return ev.code === "rate_limited" ? { ...p, limited: true, phase: "error" } : { ...p, error: ev.message, phase: "error" };
            }
          });
        }
        setT((p) => (p.phase === "done" || p.phase === "error" ? p : { ...p, phase: "done", ms: { ...p.ms, total: at() } }));
      } catch (e) {
        if (!ac.signal.aborted) setT((p) => ({ ...p, error: e instanceof Error ? e.message : String(e), phase: "error" }));
      }
    })();
    return () => ac.abort();
  }, [req]);

  const bookById = useMemo(() => new Map(t.books.map((b) => [b.book.id, b.book])), [t.books]);
  const rankBefore = useMemo(() => new Map(t.hits.map((h, i) => [key(h), i])), [t.hits]);
  const shown = t.reranked.length ? t.reranked : t.hits;
  const evByHit = useMemo(() => new Map(t.evidence.map((e) => [`${e.chunk.book_id}:${e.chunk.start_char}`, e.id])), [t.evidence]);
  const evById = useMemo(() => new Map(t.evidence.map((e) => [e.id, e])), [t.evidence]);
  const href = (e: Evidence) => `/books/${e.chunk.book_id}?start=${e.chunk.start_char}&end=${e.chunk.end_char}`;
  const close = useCallback(() => setOpenEv(null), []);
  const cited = openEv ? evById.get(openEv) : undefined;
  const citedHit = cited ? shown.find((h) => key(h) === `${cited.chunk.book_id}:${cited.chunk.start_char}`) : undefined;
  const citedBook = cited ? bookById.get(cited.chunk.book_id) : undefined;
  const bookName = (id: number) => bookById.get(id)?.title ?? `Book ${id}`;

  const finished = t.phase === "done" || t.phase === "error";
  const notFound = t.answer?.type === "not_found";
  useEffect(() => {   // on a phone, fold the trace away once the answer is complete so the answer is what you see
    if (t.phase === "done") setCollapsed(true);
  }, [t.phase]);

  const copy = async () => {
    const body = t.text.replace(/\[E(\d+)\]/g, "[$1]");
    const src = t.evidence.map((e) => `[${e.id.slice(1)}] ${bookName(e.chunk.book_id)}, chapter ${e.chunk.chapter_idx + 1}, characters ${e.chunk.start_char}-${e.chunk.end_char}`);
    const text = `${req.question}\n\n${body}${src.length ? `\n\nSources:\n${src.join("\n")}` : ""}`;
    try { await navigator.clipboard.writeText(text); setCopied("ok"); } catch { setCopied("fail"); }
    setTimeout(() => setCopied(""), 2500);
  };

  const answerParts = t.text.split(/(\[E\d+\])/g).map((part, i) => {
    const m = /^\[(E\d+)\]$/.exec(part);
    if (!m) return <span key={i}>{part}</span>;
    const ev = evById.get(m[1]);
    const n = m[1].slice(1);
    if (!ev) return <sup key={i} className="muted">[{n}]</sup>;
    return (
      <Chip key={i} active={openEv === m[1] || hover === m[1]} aria-label={`Citation ${n}: show the passage`} data-testid="citation"
        onClick={() => setOpenEv(m[1])} onMouseEnter={() => setHover(m[1])} onMouseLeave={() => setHover(null)}>{n}</Chip>
    );
  });

  return (
    <section aria-label={label ?? "Answer trace"} data-phase={t.phase} className="stack">
      {label && <h2 style={{ margin: 0 }}>{label}</h2>}
      <div className="turn-q">{req.question}</div>
      <div role="status" aria-live="polite" className="sr-only">{`Stage: ${t.phase}`}</div>
      <OrbStatus state={ORB[t.phase]} done={finished} message={t.limited ? "Answer limit reached" : t.phase === "error" ? "Stopped" : finished ? "Done" : undefined} />
      {t.error && <ErrorNote error={t.error} what="The run stopped" />}
      {t.limited && <div className="note" role="status" data-testid="rate-limited">Daily answer limit reached for this browser. Search results are shown; answers resume tomorrow.</div>}

      <div className={`trace${collapsed ? " collapsed" : ""}`} data-testid="trace">
        <button type="button" className="trace-toggle" aria-expanded={!collapsed} aria-controls={traceId} onClick={() => setCollapsed((c) => !c)}>
          <span className="label-mono">Retrieval trace</span>
          <span className="muted">{t.books.length ? `${t.chosen.length} of ${t.books.length} books, ${shown.length} passages` : "working"}</span>
          <span aria-hidden>{collapsed ? "+" : "-"}</span>
        </button>
        <div className="trace-body stack" id={traceId}>
          <Panel label="1 / Routing" action={<span className="label-mono">{t.books.length ? `${t.chosen.length} of ${t.books.length} chosen${t.ms.routing ? ` / ${t.ms.routing} ms` : ""}` : "which books"}</span>}>
            {t.books.length === 0 && finished && !t.error ? (
              <EmptyState label="No books matched">Routing found no books for this question. Try rephrasing it, or check that books are ingested.</EmptyState>
            ) : (
              <div className="grid" data-testid="routing">
                {t.books.map((b, i) => {
                  const chosen = t.chosen.includes(b.book.id);
                  return (
                    <Card key={b.book.id} active={chosen} data-chosen={chosen}>
                      <div className="row nowrap top">
                        <div className="initials" aria-hidden>{initials(b.book.title)}</div>
                        <div style={{ minWidth: 0 }}>
                          <div className="label-mono">No. {String(i + 1).padStart(2, "0")} / {b.book.uploaded ? "yours" : `PG ${b.book.gutenberg_id}`}</div>
                          <h3 className="card-title"><Link href={`/books/${b.book.id}`}>{b.book.title}</Link></h3>
                          <div className="muted card-meta">{b.book.author}</div>
                        </div>
                      </div>
                      <div className="row nowrap" style={{ marginTop: 12 }}>
                        <div className="bar" style={{ flex: 1 }} role="img" aria-label={`Routing score ${b.score.toFixed(2)}`}><i style={{ width: `${Math.round(b.score * 100)}%` }} /></div>
                        <span className="num">{b.score.toFixed(2)}</span>
                        {chosen && <span className="tag live">chosen</span>}
                      </div>
                    </Card>
                  );
                })}
              </div>
            )}
          </Panel>

          {t.hits.length > 0 && (
            <Panel label="2 / Passages" action={<span className="label-mono">{t.reranked.length ? `reranked${t.ms.rerank && t.ms.retrieval ? ` / ${t.ms.rerank - t.ms.retrieval} ms` : ""}` : "by fused score"}</span>}>
              <ol className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }} data-testid="passages">
                {shown.map((h, i) => {
                  const before = rankBefore.get(key(h));
                  const delta = t.reranked.length && before !== undefined ? before - i : 0;
                  const evId = evByHit.get(key(h));
                  const on = !!evId && (openEv === evId || hover === evId);
                  return (
                    <li key={key(h)}>
                      <Card active={on}>
                        <div className="row spread" style={{ marginBottom: 8 }}>
                          <span className="label-mono">#{i + 1} / {bookName(h.chunk.book_id)} / ch. {h.chunk.chapter_idx + 1}</span>
                          <div className="row" style={{ gap: 4 }} aria-label="Scores">
                            {h.bm25 != null && <Chip mono>{`bm25 ${h.bm25.toFixed(1)}`}</Chip>}
                            {h.dense != null && <Chip mono>{`dense ${h.dense.toFixed(2)}`}</Chip>}
                            {h.fused != null && <Chip mono>{`fused ${h.fused.toFixed(4)}`}</Chip>}
                            {h.rerank != null && <Chip mono>{`rerank ${h.rerank.toFixed(2)}`}</Chip>}
                            {t.reranked.length > 0 && (
                              <Chip mono tone={delta > 0 ? "up" : delta < 0 ? "down" : undefined} aria-label={delta > 0 ? `moved up ${delta}` : delta < 0 ? `moved down ${-delta}` : "unchanged rank"}>
                                {delta > 0 ? `↑ ${delta}` : delta < 0 ? `↓ ${-delta}` : "="}
                              </Chip>
                            )}
                            {evId && <Chip mono active={on}>{evId}</Chip>}
                          </div>
                        </div>
                        <Quote active={on}>{clean(h.chunk.text)}</Quote>
                      </Card>
                    </li>
                  );
                })}
              </ol>
            </Panel>
          )}
        </div>
      </div>

      {notFound && (
        <Panel label="3 / Answer" data-testid="not-found">
          <div className="stack">
            <span className="label-mono" style={{ color: "var(--ink)" }}>Not found in the library</span>
            <p className="answer" style={{ margin: 0 }}>{t.text.replace(/\[E\d+\]/g, "")}</p>
            <p className="muted" style={{ margin: 0 }}>Folio checked {shown.length} passages from {t.chosen.length} {t.chosen.length === 1 ? "book" : "books"} and found nothing that answers this, so there are no citations. Try rephrasing, or widen the search to the whole library.</p>
          </div>
        </Panel>
      )}

      {!notFound && (t.text || t.phase === "composing") && (
        <Panel label="3 / Answer" action={t.answer && <span className="label-mono">{`confidence ${t.answer.confidence.toFixed(2)}`}</span>}>
          <p className="answer" data-testid="answer">{answerParts}</p>
          {t.evidence.length > 0 && (
            <div className="row" style={{ gap: 6, marginTop: 16 }} aria-label="Sources">
              <span className="label-mono">Sources</span>
              {t.evidence.map((e) => (
                <Chip key={e.id} active={openEv === e.id} data-testid="source" onClick={() => setOpenEv(e.id)}>
                  {`${e.id.slice(1)} ${bookName(e.chunk.book_id)}`}
                </Chip>
              ))}
            </div>
          )}
        </Panel>
      )}

      {t.answer && (
        <div className="row spread" data-testid="run-meta">
          <div className="row" style={{ gap: 6 }} aria-label="Cost and latency">
            {t.ms.total != null && <Chip mono>{`latency ${secs(t.ms.total)}`}</Chip>}
            <Chip mono>{`cost $${t.answer.cost_usd_equiv.toFixed(4)} equiv.`}</Chip>
            <Chip mono>{`${t.answer.tokens_in.toLocaleString()} in / ${t.answer.tokens_out} out tokens`}</Chip>
          </div>
          {!notFound && <Button sm onClick={copy} data-testid="copy-answer">{copied === "ok" ? "Copied" : copied === "fail" ? "Copy failed" : "Copy answer with citations"}</Button>}
        </div>
      )}

      <Sheet open={!!cited} onClose={close} title={cited ? `Citation ${cited.id.slice(1)}` : "Citation"}>
        {cited && (
          <div className="stack">
            <div>
              <div className="label-mono">Source</div>
              <div style={{ fontWeight: 600 }}>{citedBook?.title ?? `Book ${cited.chunk.book_id}`}</div>
              <div className="muted" style={{ fontSize: 13 }}>{citedBook?.author ? `${citedBook.author}, ` : ""}chapter {cited.chunk.chapter_idx + 1}, characters {cited.chunk.start_char}-{cited.chunk.end_char}</div>
            </div>
            {citedHit && (
              <div className="row" style={{ gap: 4 }}>
                {citedHit.bm25 != null && <Chip mono>{`bm25 ${citedHit.bm25.toFixed(1)}`}</Chip>}
                {citedHit.dense != null && <Chip mono>{`dense ${citedHit.dense.toFixed(2)}`}</Chip>}
                {citedHit.fused != null && <Chip mono>{`fused ${citedHit.fused.toFixed(4)}`}</Chip>}
                {citedHit.rerank != null && <Chip mono>{`rerank ${citedHit.rerank.toFixed(2)}`}</Chip>}
              </div>
            )}
            <Quote active data-testid="sheet-passage">{clean(cited.chunk.text)}</Quote>
            <Button variant="primary" href={href(cited)} data-testid="open-reader">Open in the reader</Button>
          </div>
        )}
      </Sheet>
    </section>
  );
}
