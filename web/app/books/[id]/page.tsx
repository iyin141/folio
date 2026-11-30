"use client";
import { useQuery } from "@tanstack/react-query";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useRef } from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import type { Chapter } from "@/lib/types";

const PAD = 1500;   // chars of context shown around a deep-linked passage

function ReaderInner() {
  const id = Number(useParams<{ id: string }>().id);
  const sp = useSearchParams();
  const start = sp.get("start") !== null ? Number(sp.get("start")) : null;
  const end = sp.get("end") !== null ? Number(sp.get("end")) : null;
  const chapterQ = sp.get("chapter") !== null ? Number(sp.get("chapter")) : null;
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
  useEffect(() => { mark.current?.scrollIntoView({ block: "center" }); }, [text.data, start]);

  if (detail.isError) return <p className="err" role="alert">Could not load this book: {String(detail.error)}</p>;
  const b = detail.data?.book;
  const body = text.data;
  let content: React.ReactNode = <p className="muted">Loading…</p>;
  if (body) {
    const hs = start !== null && end !== null ? Math.max(0, start - body.start) : -1, he = end !== null ? end - body.start : -1;
    content = hs >= 0 && hs < body.text.length ? (
      <>{body.text.slice(0, hs)}<mark className="hl" ref={mark} data-testid="highlight">{body.text.slice(hs, he)}</mark>{body.text.slice(he)}</>
    ) : body.text;
  }

  return (
    <div style={{ paddingTop: 24 }}>
      <h1>{b?.title ?? "…"}</h1>
      <p className="muted">{b?.author}{b?.year ? `, ${b.year}` : ""}{b ? ` / PG ${b.gutenberg_id} / ${b.n_chunks} passages` : ""}</p>
      <div className="reader">
        <nav aria-label="Chapters">
          <h2 style={{ fontSize: "1rem" }}>Chapters</h2>
          <ul className="toc">
            {chapters.map((c) => (
              <li key={c.idx}><Link href={`/books/${id}?chapter=${c.idx}`} aria-current={chapter?.idx === c.idx ? "true" : undefined}>{c.idx + 1}. {c.title ?? "Untitled"}</Link></li>
            ))}
          </ul>
        </nav>
        <article className="text" aria-label={chapter ? `Chapter ${chapter.idx + 1}` : "Text"} data-testid="reader-text">{content}</article>
        <aside className="card" aria-label="Margin note">
          <h2 style={{ fontSize: "1rem" }}>Margin note</h2>
          {start !== null ? <p className="muted" style={{ fontSize: ".9rem" }}>Highlighted passage: characters {start}-{end}.</p> : <p className="muted" style={{ fontSize: ".9rem" }}>Open a citation from an answer to see its passage highlighted.</p>}
          <p className="muted" style={{ fontSize: ".9rem" }}>Eval questions that cite this passage: none recorded (mock).</p>
        </aside>
      </div>
    </div>
  );
}

export default function ReaderPage() {
  return <Suspense fallback={<p className="muted">Loading…</p>}><ReaderInner /></Suspense>;
}
