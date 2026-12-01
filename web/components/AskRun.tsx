"use client";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { askStream } from "@/lib/api";
import type { AskRequest, BookHit, Evidence, Answer, Hit } from "@/lib/types";
import Chip from "./ui/Chip";
import EmptyState from "./ui/EmptyState";
import ErrorNote from "./ui/ErrorNote";
import OrbStatus, { type OrbPhase } from "./ui/OrbStatus";
import Panel from "./ui/Panel";
import Quote from "./ui/Quote";
import Sheet from "./ui/Sheet";

type Phase = "routing" | "retrieval" | "rerank" | "composing" | "done" | "error";
interface Trace {
  phase: Phase; books: BookHit[]; chosen: number[]; hits: Hit[]; reranked: Hit[]; text: string;
  answer: Answer | null; evidence: Evidence[]; error: string | null; limited: boolean;
}
const INIT: Trace = { phase: "routing", books: [], chosen: [], hits: [], reranked: [], text: "", answer: null, evidence: [], error: null, limited: false };

const initials = (t: string) => t.split(/\s+/).filter((w) => /^[A-Z]/.test(w) && w.length > 2).slice(0, 2).map((w) => w[0]).join("") || t.slice(0, 2).toUpperCase();
const key = (h: Hit) => `${h.chunk.book_id}:${h.chunk.start_char}`;
const clean = (s: string) => s.replace(/^CHAPTER[^\n]*\n+/, "");

export default function AskRun({ req, label }: { req: AskRequest; label?: string }) {
  const [t, setT] = useState<Trace>(INIT);
  const [openEv, setOpenEv] = useState<string | null>(null);
  const [hover, setHover] = useState<string | null>(null);
  const ctl = useRef<AbortController | null>(null);

  useEffect(() => {
    setT(INIT);
    setOpenEv(null);
    const ac = new AbortController();
    ctl.current = ac;
    (async () => {
      try {
        for await (const ev of askStream(req, ac.signal)) {
          setT((p) => {
            switch (ev.event) {
              case "routing": return { ...p, books: ev.books, chosen: ev.chosen, phase: "retrieval" };
              case "retrieval": return { ...p, hits: ev.hits, phase: "rerank" };
              case "rerank": return { ...p, reranked: ev.hits, phase: "composing" };
              case "token": return { ...p, text: p.text + ev.text, phase: "composing" };
              case "citations": return { ...p, answer: ev.answer, evidence: ev.evidence, phase: "done" };
              case "error": return ev.code === "rate_limited" ? { ...p, limited: true, phase: "error" } : { ...p, error: ev.message, phase: "error" };
            }
          });
        }
        setT((p) => (p.phase === "done" || p.phase === "error" ? p : { ...p, phase: "done" }));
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

  const orbPhase: OrbPhase = t.phase === "done" || t.phase === "error" ? "idle" : t.phase;
  const finished = t.phase === "done" || t.phase === "error";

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
      <OrbStatus phase={orbPhase} done={finished} message={t.limited ? "Answer limit reached" : t.phase === "error" ? "Stopped" : finished ? "Done" : undefined} />
      {t.error && <ErrorNote error={t.error} what="The run stopped" />}
      {t.limited && <div className="note" role="status" data-testid="rate-limited">Daily answer limit reached for this browser. Search results are shown; answers resume tomorrow.</div>}

      <Panel label="1 / Routing" action={<span className="label-mono">{t.books.length ? `${t.chosen.length} of ${t.books.length} chosen` : "which books"}</span>}>
        {t.books.length === 0 && finished && !t.error ? (
          <EmptyState label="No books matched">Routing found no books for this question. Try rephrasing it, or check that books are ingested.</EmptyState>
        ) : (
          <div className="grid" data-testid="routing">
            {t.books.map((b, i) => {
              const chosen = t.chosen.includes(b.book.id);
              return (
                <article key={b.book.id} className={`panel${chosen ? " chosen" : ""}`} data-chosen={chosen}>
                  <div className="body">
                    <div className="row" style={{ flexWrap: "nowrap", alignItems: "flex-start" }}>
                      <div className="initials" aria-hidden>{initials(b.book.title)}</div>
                      <div style={{ minWidth: 0 }}>
                        <div className="label-mono">No. {String(i + 1).padStart(2, "0")} / {b.book.uploaded ? "yours" : `PG ${b.book.gutenberg_id}`}</div>
                        <h3 style={{ margin: "2px 0" }}><Link href={`/books/${b.book.id}`}>{b.book.title}</Link></h3>
                        <div className="muted" style={{ fontSize: 13 }}>{b.book.author}</div>
                      </div>
                    </div>
                    <div className="row" style={{ marginTop: 12, flexWrap: "nowrap" }}>
                      <div className="bar" style={{ flex: 1 }} role="img" aria-label={`Routing score ${b.score.toFixed(2)}`}><i style={{ width: `${Math.round(b.score * 100)}%` }} /></div>
                      <span className="num">{b.score.toFixed(2)}</span>
                      {chosen && <span className="tag live">chosen</span>}
                    </div>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </Panel>

      {t.hits.length > 0 && (
        <Panel label="2 / Passages" action={<span className="label-mono">{t.reranked.length ? "reranked" : "by fused score"}</span>}>
          <ol className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }} data-testid="passages">
            {shown.map((h, i) => {
              const before = rankBefore.get(key(h));
              const delta = t.reranked.length && before !== undefined ? before - i : 0;
              const evId = evByHit.get(key(h));
              const b = bookById.get(h.chunk.book_id);
              return (
                <li key={key(h)}>
                  <div className="row" style={{ justifyContent: "space-between", marginBottom: 6 }}>
                    <span className="label-mono">#{i + 1} / {b?.title ?? `book ${h.chunk.book_id}`} / ch. {h.chunk.chapter_idx + 1}</span>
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
                      {evId && <Chip mono active={openEv === evId || hover === evId}>{evId}</Chip>}
                    </div>
                  </div>
                  <Quote active={!!evId && (openEv === evId || hover === evId)}>{clean(h.chunk.text)}</Quote>
                </li>
              );
            })}
          </ol>
        </Panel>
      )}

      {(t.text || t.phase === "composing") && (
        <Panel label="3 / Answer" action={t.answer && <span className="label-mono">{`confidence ${t.answer.confidence.toFixed(2)} / $${t.answer.cost_usd_equiv.toFixed(4)} equiv.`}</span>}>
          <p className="answer" data-testid="answer">{answerParts}</p>
          {t.evidence.length > 0 && (
            <div className="row" style={{ gap: 6, marginTop: 16 }} aria-label="Sources">
              <span className="label-mono">Sources</span>
              {t.evidence.map((e) => (
                <Chip key={e.id} active={openEv === e.id} data-testid="source" onClick={() => setOpenEv(e.id)}>
                  {`${e.id.slice(1)} ${bookById.get(e.chunk.book_id)?.title ?? `Book ${e.chunk.book_id}`}`}
                </Chip>
              ))}
            </div>
          )}
        </Panel>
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
            <Link href={href(cited)} className="btn" data-testid="open-reader">Open in the reader</Link>
          </div>
        )}
      </Sheet>
    </section>
  );
}
