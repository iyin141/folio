"use client";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import Button from "@/components/ui/Button";
import Card, { initials } from "@/components/ui/Card";
import Chip from "@/components/ui/Chip";
import EmptyState from "@/components/ui/EmptyState";
import ErrorNote from "@/components/ui/ErrorNote";
import PageHeader from "@/components/ui/PageHeader";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { api } from "@/lib/api";

export default function BooksPage() {
  const books = useQuery({ queryKey: ["books", "all"], queryFn: () => api.books(0, 200) });
  const [f, setF] = useState("");
  const d = books.data;
  const items = (d?.items ?? []).filter((b) => `${b.title} ${b.author ?? ""}`.toLowerCase().includes(f.trim().toLowerCase()));
  return (
    <div className="stack">
      <PageHeader title="Books" description="Every book in the library. Open one to read it chapter by chapter." />
      {books.isError && <ErrorNote error={books.error} what="The book list did not load" />}
      {books.isPending && <SkeletonRows n={6} />}
      {d && d.total === 0 && (
        <EmptyState label="No books yet" action={<Button sm href="/about">How books get added</Button>}>
          The library is empty. Books appear here after the ingest pipeline has run.
        </EmptyState>
      )}
      {d && d.total > 0 && (
        <>
          <div className="row spread">
            <div>
              <label className="label-mono lbl" htmlFor="bf">Filter by title or author</label>
              <input id="bf" className="input" style={{ maxWidth: 360 }} value={f} onChange={(e) => setF(e.target.value)} placeholder="Austen, Moby Dick" />
            </div>
            <span className="label-mono" data-testid="books-count">{`${items.length} of ${d.total.toLocaleString()}`}</span>
          </div>
          <div className="grid" data-testid="books-grid" role="list" aria-label="Books in the library">
            {items.map((b) => (
              <div key={b.id} role="listitem" data-title={b.title}>
                <Card href={`/books/${b.id}`} title={b.title} meta={b.author ?? "Unknown author"}
                  eyebrow={<>{b.uploaded ? "yours" : `PG ${b.gutenberg_id}`}{b.year ? ` / ${b.year}` : ""}</>}>
                  <div className="row spread" style={{ marginTop: 12 }}>
                    <span className="initials" aria-hidden>{initials(b.title)}</span>
                    <span className="row" style={{ gap: 6 }}>
                      {b.uploaded && <Chip>yours</Chip>}
                      <span className="label-mono">{b.n_chunks.toLocaleString()} passages</span>
                    </span>
                  </div>
                </Card>
              </div>
            ))}
          </div>
          {items.length === 0 && <EmptyState label="No match">No book matches that filter. Clear it to see the whole library.</EmptyState>}
        </>
      )}
    </div>
  );
}
