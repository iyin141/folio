"use client";
import { useQuery } from "@tanstack/react-query";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import Button from "@/components/ui/Button";
import { initials } from "@/components/ui/Card";
import EmptyState from "@/components/ui/EmptyState";
import ErrorNote from "@/components/ui/ErrorNote";
import PageHeader from "@/components/ui/PageHeader";
import Panel from "@/components/ui/Panel";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { api } from "@/lib/api";
import type { Chapter } from "@/lib/types";

const PAD = 1500;   // chars of context shown around a deep-linked passage

function ReaderInner() {
  const id = Number(useParams<{ id: string }>().id);
  const sp = useSearchParams();
  const start = sp.get("start") !== null ? Number(sp.get("start")) : null;
  const end = sp.get("end") !== null ? Number(sp.get("end")) : null;
  const chapterQ = sp.get("chapter") !== null ? Number(sp.get("chapter")) : null;
  const router = useRouter();
  const n = sp.get("n"), score = sp.get("score"), from = sp.get("from");
  const askQ = from?.startsWith("?") ? new URLSearchParams(from).get("q") : null;   // the Ask query that sent us here
  const [follow, setFollow] = useState("");
  const [sel, setSel] = useState<{ x: number; y: number; text: string } | null>(null);   // floating toolbar for selected text
  const detail = useQuery({ queryKey: ["book", id], queryFn: () => api.book(id) });
  const chapters = detail.data?.chapters ?? [];

  const chapter: Chapter | undefined = useMemo(() => {
    if (start !== null) return chapters.find((c) => start >= c.start_char && start < c.end_char);
    return chapters[chapterQ ?? 0];
  }, [chapters, start, chapterQ]);

  // fetch the chapter (cap at the passage endpoint's 20k limit; windowed around the highlight if longer)
  const win = useMemo(() => {
    if (!chapter) return null;
    let a = chapter.start_char, b = chapter.end_char;
    if (b - a > 20000) {
      const centre = start ?? a;
      a = Math.max(chapter.start_char, centre - PAD); b = Math.min(chapter.end_char, a + 20000);
    }
    return { a, b };
  }, [chapter, start]);
  const text = useQuery({ queryKey: ["passage", id, win?.a, win?.b], queryFn: () => api.passage(id, win!.a, win!.b), enabled: !!win });
  const mark = useRef<HTMLElement>(null);
  useEffect(() => {   // hide the selection toolbar once nothing is selected
    const f = () => { if (window.getSelection()?.isCollapsed) setSel(null); };
    document.addEventListener("selectionchange", f);
    return () => document.removeEventListener("selectionchange", f);
  }, []);
  useEffect(() => { mark.current?.scrollIntoView({ block: "center" }); }, [text.data, start]);

  if (detail.isError) return <div className="stack"><PageHeader title="Book not available" /><ErrorNote error={detail.error} what="Could not load this book" /><Button href="/books" style={{ width: "fit-content" }}>Back to books</Button></div>;
  const b = detail.data?.book;
  const body = text.data;
  let content: React.ReactNode = <SkeletonRows n={8} h={16} />;
  if (text.isError) content = <ErrorNote error={text.error} what="Could not load the text" />;
  else if (detail.isSuccess && chapters.length === 0) content = <EmptyState label="No chapters">This book has no chapters recorded yet, so there is no text to show. It may still be ingesting.</EmptyState>;
  else if (body) {
    const hs = start !== null && end !== null ? Math.max(0, start - body.start) : -1, he = end !== null ? end - body.start : -1;
    content = hs >= 0 && hs < body.text.length ? (
      <>{body.text.slice(0, hs)}<mark className="hl cited" ref={mark} data-testid="highlight">{body.text.slice(hs, he)}</mark>{body.text.slice(he)}</>
    ) : body.text;
  }
  const prev = chapter && chapter.idx > 0 ? chapter.idx - 1 : null;
  const next = chapter && chapter.idx < chapters.length - 1 ? chapter.idx + 1 : null;
  const nav = (where: string) => (
    <nav className="chapter-nav" aria-label={`Chapter navigation (${where})`}>
      {prev !== null ? <Button sm href={`/books/${id}?chapter=${prev}`}>Previous chapter</Button> : <span />}
      {chapter && <span className="label-mono">Chapter {chapter.idx + 1} / {chapters.length}</span>}
      {next !== null ? <Button sm href={`/books/${id}?chapter=${next}`}>Next chapter</Button> : <span />}
    </nav>
  );
  const cite = () => `${b?.title ?? "Book"}${b?.author ? `, ${b.author}` : ""}, chapter ${chapter ? chapter.idx + 1 : "?"}`;
  const pick = () => {   // selection toolbar: Cite, Ask about selection, Copy
    const g = window.getSelection();
    const text = g?.toString().trim() ?? "";
    if (!g || g.isCollapsed || !text) { setSel(null); return; }
    const r = g.getRangeAt(0).getBoundingClientRect();
    setSel({ x: Math.max(8, Math.min(r.left + r.width / 2, window.innerWidth - 8)), y: Math.max(8, r.top - 8), text });
  };
  const clip = (t: string) => { try { void navigator.clipboard.writeText(t); } catch { /* no clipboard */ } setSel(null); };
  const hasCite = start !== null && !!chapter;
  const askBook = (q: string) => router.push(`/?book=${id}${q.trim() ? `&q=${encodeURIComponent(q.trim())}` : ""}`);

  return (
    <div className="stack">
      <PageHeader title={b?.title ?? "Loading"} description={b ? `${b.author ?? "Unknown author"}${b.year ? `, ${b.year}` : ""} / ${b.uploaded ? "your upload" : `PG ${b.gutenberg_id}`} / ${b.n_chunks} passages` : undefined} />
      <div className="reader3">
        {chapters.length > 0 && (
          <div className="chapter-bar">
            <label className="sr-only" htmlFor="chap">Chapter</label>
            <select id="chap" className="select" value={chapter?.idx ?? 0} onChange={(e) => router.push(`/books/${id}?chapter=${e.target.value}`)}>
              {chapters.map((c) => <option key={c.idx} value={c.idx}>Ch. {c.idx + 1}{hasCite && chapter?.idx === c.idx ? " · cited passage" : ""}: {c.title ?? "Untitled"}</option>)}
            </select>
          </div>
        )}
        <aside className="reader-nav">
          <Panel label="Chapter nav" action={<span className="label-mono">TOC</span>} className="toc-panel">
            {b && (
              <div className="row nowrap top" style={{ marginBottom: 12 }}>
                <div className="initials" aria-hidden>{initials(b.title)}</div>
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontWeight: 600 }}>{b.title}</div>
                  <div className="muted" style={{ fontSize: 13 }}>{b.author ?? "Unknown author"}{b.year ? ` · ${b.year}` : ""}</div>
                </div>
              </div>
            )}
            <nav aria-label="Chapters">
              <ul className="toc">
                {chapters.map((c) => (
                  <li key={c.idx}>
                    <Link href={`/books/${id}?chapter=${c.idx}`} aria-current={chapter?.idx === c.idx ? "true" : undefined}>{c.idx + 1}. {c.title ?? "Untitled"}{hasCite && chapter?.idx === c.idx && <span className="tag live" style={{ marginLeft: 8 }}>1 hit</span>}</Link>
                    {hasCite && chapter?.idx === c.idx && <button type="button" className="toc-hit" onClick={() => mark.current?.scrollIntoView({ block: "center" })}>→ Cited passage{n ? ` [${n}]` : ""}</button>}
                  </li>
                ))}
              </ul>
            </nav>
          </Panel>
        </aside>
        <Panel className="reader-page" label="Book page and highlighted passage" action={nav("top")}>
          <div className="stack">
            <div className="cite-cap" data-testid="margin-note">
              {start !== null ? (
                <>
                  <span className="label-mono" style={{ color: "var(--ink)" }}>{n ? `Cited passage [${n}]${score ? ` · score ${score}` : ""}` : "Highlighted passage"} · characters {start}-{end}</span>
                  {askQ && <span className="muted"> Matched query: “{askQ}”</span>}
                </>
              ) : "Open a citation from an answer to see its passage highlighted."}
            </div>
            <article className="text" aria-label={chapter ? `Chapter ${chapter.idx + 1}` : "Text"} data-testid="reader-text" onMouseUp={pick} onKeyUp={pick}>{content}</article>
            {nav("bottom")}
          </div>
        </Panel>
        <aside className="reader-ctx">
          <Panel label="Citation context">
            <div className="stack">
              {from !== null ? (
                <div>
                  <div className="label-mono">Jumped from Ask query</div>
                  <p style={{ margin: "4px 0 8px" }}>{askQ ? `“${askQ}”` : "an Ask answer"}</p>
                  <Link href={`/${from}`} className="btn sm">← Back to Ask answer</Link>
                </div>
              ) : <p className="muted" style={{ margin: 0, fontSize: 14 }}>Open a citation from an answer and the question you came from shows up here.</p>}
              <form onSubmit={(e) => { e.preventDefault(); askBook(follow); }} aria-label="Ask about this book">
                <label className="label-mono lbl" htmlFor="follow">Ask this book</label>
                <input id="follow" className="input" value={follow} onChange={(e) => setFollow(e.target.value)} placeholder="Ask a follow-up about this book..." />
                <Button variant="primary" type="submit" sm style={{ marginTop: 8 }}>Ask this book →</Button>
              </form>
            </div>
          </Panel>
        </aside>
      </div>
      {sel && (
        <div className="sel-bar" role="toolbar" aria-label="Selected text" style={{ left: sel.x, top: sel.y }} onMouseDown={(e) => e.preventDefault()}>
          <button type="button" onClick={() => clip(`“${sel.text}” (${cite()})`)}>Cite</button>
          <button type="button" onClick={() => askBook(sel.text)}>Ask about selection</button>
          <button type="button" onClick={() => clip(sel.text)}>Copy</button>
        </div>
      )}
    </div>
  );
}

export default function ReaderPage() {
  return <Suspense fallback={<SkeletonRows n={6} />}><ReaderInner /></Suspense>;
}
