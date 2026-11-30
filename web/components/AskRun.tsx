"use client";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { askStream } from "@/lib/api";
import type { AskRequest, BookHit, Evidence, Answer, Hit } from "@/lib/types";
import Orb, { type OrbState } from "./Orb";

type Phase = "routing" | "retrieval" | "rerank" | "composing" | "done" | "error";
interface Trace {
  phase: Phase; books: BookHit[]; chosen: number[]; hits: Hit[]; reranked: Hit[]; text: string;
  answer: Answer | null; evidence: Evidence[]; error: string | null;
}
const INIT: Trace = { phase: "routing", books: [], chosen: [], hits: [], reranked: [], text: "", answer: null, evidence: [], error: null };
const ORB: Record<Phase, OrbState | null> = { routing: "searching", retrieval: "connecting", rerank: "solving", composing: "composing", done: null, error: null };

const initials = (t: string) => t.split(/\s+/).filter((w) => /^[A-Z]/.test(w) && w.length > 2).slice(0, 2).map((w) => w[0]).join("") || t.slice(0, 2).toUpperCase();
const key = (h: Hit) => `${h.chunk.book_id}:${h.chunk.start_char}`;

export default function AskRun({ req, label }: { req: AskRequest; label?: string }) {
  const [t, setT] = useState<Trace>(INIT);
  const [active, setActive] = useState<string | null>(null);
  const ctl = useRef<AbortController | null>(null);

  useEffect(() => {
    setT(INIT);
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
              case "error": return { ...p, error: ev.message, phase: "error" };
            }
          });
        }
        setT((p) => (p.phase === "done" || p.phase === "error" ? p : { ...p, phase: "done" }));
      } catch (e) {
        if (!ac.signal.aborted) setT((p) => ({ ...p, error: String(e), phase: "error" }));
      }
    })();
    return () => ac.abort();
  }, [req]);

  const bookById = useMemo(() => new Map(t.books.map((b) => [b.book.id, b.book])), [t.books]);
  const rankBefore = useMemo(() => new Map(t.hits.map((h, i) => [key(h), i])), [t.hits]);
  const shown = t.reranked.length ? t.reranked : t.hits;
  const evByHit = useMemo(() => new Map(t.evidence.map((e) => [`${e.chunk.book_id}:${e.chunk.start_char}`, e.id])), [t.evidence]);
  const orb = ORB[t.phase];
  const evById = new Map(t.evidence.map((e) => [e.id, e]));
  const href = (e: Evidence) => `/books/${e.chunk.book_id}?start=${e.chunk.start_char}&end=${e.chunk.end_char}`;

  const answerParts = t.text.split(/(\[E\d+\])/g).map((part, i) => {
    const m = /^\[(E\d+)\]$/.exec(part);
    if (!m) return <span key={i}>{part}</span>;
    const ev = evById.get(m[1]);
    const n = m[1].slice(1);
    if (!ev) return <sup key={i} className="muted">[{n}]</sup>;
    return <Link key={i} href={href(ev)} className={`cite${active === m[1] ? " on" : ""}`} aria-label={`Citation ${n}: open passage in the reader`} onMouseEnter={() => setActive(m[1])} onMouseLeave={() => setActive(null)} data-testid="citation">{n}</Link>;
  });

  return (
    <section aria-label={label ?? "Answer trace"} data-phase={t.phase}>
      {label && <h2 style={{ borderBottom: "2px solid var(--accent)", paddingBottom: 6 }}>{label}</h2>}
      <div role="status" aria-live="polite" className="sr-only">{`Stage: ${t.phase}`}</div>
      {t.error && <p className="err" role="alert">{t.error}</p>}

      <div className="step"><Orb state={orb === "searching" ? "searching" : null} done={!!t.books.length} /><h2>1. Routing</h2><span className="muted">which books</span></div>
      <div className="grid cols3" data-testid="routing">
        {t.books.map((b, i) => {
          const chosen = t.chosen.includes(b.book.id);
          return (
            <article key={b.book.id} className={`card${chosen ? " chosen" : ""}`} data-chosen={chosen}>
              <div className="row" style={{ flexWrap: "nowrap", alignItems: "flex-start" }}>
                <div className="initials" aria-hidden>{initials(b.book.title)}</div>
                <div style={{ minWidth: 0 }}>
                  <div className="catno">No. {String(i + 1).padStart(2, "0")} / PG {b.book.gutenberg_id}</div>
                  <h3 style={{ margin: "2px 0" }}><Link href={`/books/${b.book.id}`}>{b.book.title}</Link></h3>
                  <div className="muted" style={{ fontSize: ".85rem" }}>{b.book.author}</div>
                </div>
              </div>
              <div className="row" style={{ marginTop: 10, flexWrap: "nowrap" }}>
                <div className="bar" style={{ flex: 1 }} role="img" aria-label={`Routing score ${b.score.toFixed(2)}`}><i style={{ width: `${Math.round(b.score * 100)}%` }} /></div>
                <span className="catno">{b.score.toFixed(2)}</span>
                {chosen && <span className="tag" style={{ borderColor: "var(--accent)", color: "var(--accent)" }}>chosen</span>}
              </div>
            </article>
          );
        })}
      </div>

      {t.hits.length > 0 && (
        <>
          <div className="step"><Orb state={orb === "connecting" ? "connecting" : orb === "solving" ? "solving" : null} done={t.phase === "composing" || t.phase === "done"} /><h2>2. Passages</h2><span className="muted">{t.reranked.length ? "reranked" : "by fused score"}</span></div>
          <ol className="grid" style={{ listStyle: "none", padding: 0, margin: 0 }} data-testid="passages">
            {shown.map((h, i) => {
              const before = rankBefore.get(key(h));
              const delta = t.reranked.length && before !== undefined ? before - i : 0;
              const evId = evByHit.get(key(h));
              const b = bookById.get(h.chunk.book_id);
              return (
                <li key={key(h)} className={`card passage-card${evId && active === evId ? " active" : ""}`}>
                  <div className="row" style={{ justifyContent: "space-between" }}>
                    <span className="catno">#{i + 1} / {b?.title ?? `book ${h.chunk.book_id}`} / ch. {h.chunk.chapter_idx + 1}</span>
                    <div className="scores" aria-label="Scores">
                      {h.bm25 != null && <span className="pill">bm25 {h.bm25.toFixed(1)}</span>}
                      {h.dense != null && <span className="pill">dense {h.dense.toFixed(2)}</span>}
                      {h.fused != null && <span className="pill">fused {h.fused.toFixed(4)}</span>}
                      {h.rerank != null && <span className="pill">rerank {h.rerank.toFixed(2)}</span>}
                      {t.reranked.length > 0 && (
                        <span className={`pill ${delta > 0 ? "up" : delta < 0 ? "down" : ""}`} aria-label={delta > 0 ? `moved up ${delta}` : delta < 0 ? `moved down ${-delta}` : "unchanged rank"}>
                          {delta > 0 ? `↑ ${delta}` : delta < 0 ? `↓ ${-delta}` : "="}
                        </span>
                      )}
                      {evId && <span className="pill" style={{ borderColor: "var(--accent)", color: "var(--accent)" }}>{evId}</span>}
                    </div>
                  </div>
                  <p className="passage">{h.chunk.text.replace(/^CHAPTER[^\n]*\n+/, "")}</p>
                </li>
              );
            })}
          </ol>
        </>
      )}

      {(t.text || t.phase === "composing") && (
        <>
          <div className="step"><Orb state={t.phase === "composing" ? "composing" : null} done={t.phase === "done"} /><h2>3. Answer</h2>
            {t.answer && <span className="muted">confidence {t.answer.confidence.toFixed(2)} / ${t.answer.cost_usd_equiv.toFixed(4)} equiv.</span>}</div>
          <div className="card"><p className="answer" data-testid="answer" style={{ margin: 0 }}>{answerParts}</p></div>
          {t.evidence.length > 0 && (
            <ul style={{ listStyle: "none", padding: 0, margin: "10px 0 0" }} aria-label="Sources">
              {t.evidence.map((e) => (
                <li key={e.id} className="muted" style={{ fontSize: ".9rem" }}>
                  <span className="cite on" style={{ verticalAlign: "baseline" }}>{e.id.slice(1)}</span>{" "}
                  <Link href={href(e)} data-testid="source">{bookById.get(e.chunk.book_id)?.title ?? `Book ${e.chunk.book_id}`}, chars {e.chunk.start_char}-{e.chunk.end_char}</Link>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  );
}
