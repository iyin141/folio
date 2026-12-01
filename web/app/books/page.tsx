"use client";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import Chip from "@/components/ui/Chip";
import DataTable from "@/components/ui/DataTable";
import EmptyState from "@/components/ui/EmptyState";
import ErrorNote from "@/components/ui/ErrorNote";
import PageHeader from "@/components/ui/PageHeader";
import Panel from "@/components/ui/Panel";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { api } from "@/lib/api";

export default function BooksPage() {
  const books = useQuery({ queryKey: ["books", "all"], queryFn: () => api.books(0, 200) });
  const d = books.data;
  return (
    <div className="stack">
      <PageHeader title="Books" description="Every book in the library. Open one to read it chapter by chapter." />
      {books.isError && <ErrorNote error={books.error} what="The book list did not load" />}
      {books.isPending && <Panel label="Books"><SkeletonRows n={6} /></Panel>}
      {d && d.total === 0 && (
        <EmptyState label="No books yet" action={<Link href="/about" className="btn sm">How books get added</Link>}>
          The library is empty. Books appear here after the ingest pipeline has run.
        </EmptyState>
      )}
      {d && d.total > 0 && (
        <Panel label="Library" flush action={<span className="label-mono">{`${d.items.length} of ${d.total.toLocaleString()}`}</span>}>
          <DataTable caption="Books in the library" testId="books-table">
            <thead><tr><th scope="col">Title</th><th scope="col">Author</th><th scope="col" className="r">Year</th><th scope="col" className="r">Passages</th></tr></thead>
            <tbody>
              {d.items.map((b) => (
                <tr key={b.id}>
                  <td><Link href={`/books/${b.id}`}>{b.title}</Link>{b.uploaded && <> <Chip>yours</Chip></>}</td>
                  <td>{b.author ?? "Unknown"}</td>
                  <td className="r">{b.year ?? ""}</td>
                  <td className="r">{b.n_chunks.toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </DataTable>
        </Panel>
      )}
    </div>
  );
}
