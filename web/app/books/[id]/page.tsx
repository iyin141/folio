"use client";
import { useQuery } from "@tanstack/react-query";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useRef } from "react";
import Link from "next/link";
import Button from "@/components/ui/Button";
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
      {prev !== null ? <Button href={`/books/${id}?chapter=${prev}`}>Previous chapter</Button> : <span />}
      {next !== null ? <Button href={`/books/${id}?chapter=${next}`}>Next chapter</Button> : <span />}
    </nav>
  );

  return (
    <div className="stack">
      <PageHeader title={b?.title ?? "Loading"} description={b ? `${b.author ?? "Unknown author"}${b.year ? `, ${b.year}` : ""} / ${b.uploaded ? "your upload" : `PG ${b.gutenberg_id}`} / ${b.n_chunks} passages` : undefined} />
      <div className="reader">
        <Panel label="Chapters" flush className="toc-panel">
          <nav aria-label="Chapters">
            <ul className="toc">
              {chapters.map((c) => (
                <li key={c.idx}><Link href={`/books/${id}?chapter=${c.idx}`} aria-current={chapter?.idx === c.idx ? "true" : undefined}>{c.idx + 1}. {c.title ?? "Untitled"}</Link></li>
              ))}
            </ul>
          </nav>
        </Panel>
        <div className="stack">
          <div className="row spread">
            <p className="muted" style={{ margin: 0, fontSize: 14 }} data-testid="margin-note">
              {start !== null ? `Highlighted passage: characters ${start}-${end}.` : "Open a citation from an answer to see its passage highlighted."}
            </p>
            <Button sm href={`/?book=${id}`}>Ask about this book</Button>
          </div>
          {nav("top")}
          <Panel label={chapter ? `Chapter ${chapter.idx + 1}${chapter.title ? `: ${chapter.title}` : ""}` : "Text"}>
            <article className="text" aria-label={chapter ? `Chapter ${chapter.idx + 1}` : "Text"} data-testid="reader-text">{content}</article>
          </Panel>
          {nav("bottom")}
        </div>
      </div>
    </div>
  );
}

export default function ReaderPage() {
  return <Suspense fallback={<SkeletonRows n={6} />}><ReaderInner /></Suspense>;
}
