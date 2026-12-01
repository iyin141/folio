"use client";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import AskRun from "@/components/AskRun";
import EmptyState from "@/components/ui/EmptyState";
import ErrorNote from "@/components/ui/ErrorNote";
import PageHeader from "@/components/ui/PageHeader";
import Panel from "@/components/ui/Panel";
import { api } from "@/lib/api";
import type { AskRequest, AskScope, Budget } from "@/lib/types";

const METHODS = ["bm25", "dense", "hybrid", "hybrid-rerank", "two-stage", "two-stage-dos", "raptor", "oracle-book"];
const SCOPES: [AskScope, string][] = [["all", "Both"], ["library", "Library"], ["mine", "My uploads"]];
const EXAMPLE = "Why does Elizabeth Bennet refuse Mr. Darcy's first proposal?";

export default function AskPage() {
  return <Suspense><Ask /></Suspense>;
}

function Ask() {
  const [q, setQ] = useState("");
  const [bookId, setBookId] = useState(useSearchParams().get("book") ?? "");   // /?book=ID from My uploads
  const [scope, setScope] = useState<AskScope>("all");
  const [method, setMethod] = useState("two-stage");
  const [method2, setMethod2] = useState("hybrid");
  const [budget, setBudget] = useState<Budget>("4k");
  const [compare, setCompare] = useState(false);
  const [runs, setRuns] = useState<{ req: AskRequest; label?: string }[]>([]);
  const books = useQuery({ queryKey: ["books"], queryFn: () => api.books(0, 500) });
  const emptyLibrary = books.isSuccess && books.data.total === 0;
  const visible = (books.data?.items ?? []).filter((b) => scope === "all" || (scope === "mine") === b.uploaded);
  const picked = visible.some((b) => String(b.id) === bookId) ? bookId : "";

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const question = q.trim();
    if (!question || emptyLibrary) return;
    const base = { question, book_id: picked ? Number(picked) : null, budget, scope };
    setRuns(compare ? [{ req: { ...base, method }, label: `${method} (${budget})` }, { req: { ...base, method: method2 }, label: `${method2} (${budget})` }] : [{ req: { ...base, method } }]);
  };

  return (
    <div className="stack">
      <PageHeader title="Ask a library" description="Folio routes your question to the right books, pulls the passages, and shows every step, so you can check the answer against the page it came from." />
      {books.isError && <ErrorNote error={books.error} what="The book list did not load" />}
      {emptyLibrary && (
        <EmptyState label="The library is empty" action={<Link href="/about" className="btn sm">How books get added</Link>}>
          No books have been ingested yet, so there is nothing to ask. Once the ingest pipeline has run, questions will route to the books it holds.
        </EmptyState>
      )}
      <Panel label="Your question">
        <form className="stack" onSubmit={submit} aria-label="Ask a question">
          <div>
            <label className="label-mono lbl" htmlFor="q">Question</label>
            <textarea id="q" className="textarea" value={q} onChange={(e) => setQ(e.target.value)} placeholder={EXAMPLE} />
          </div>
          <div className="row" style={{ alignItems: "flex-end" }}>
            <fieldset style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>
              <legend className="label-mono lbl" style={{ padding: 0 }}>Search in</legend>
              <div className="row" style={{ gap: 12 }}>
                {SCOPES.map(([v, l]) => (
                  <label key={v} className="check"><input type="radio" name="scope" value={v} checked={scope === v} onChange={() => setScope(v)} /> {l}</label>
                ))}
              </div>
            </fieldset>
            <div>
              <label className="label-mono lbl" htmlFor="book">Limit to book</label>
              <select id="book" className="select" value={picked} onChange={(e) => setBookId(e.target.value)}>
                <option value="">{scope === "mine" ? "All my uploads" : scope === "library" ? "Whole library" : "Everything"}</option>
                {visible.map((b) => <option key={b.id} value={b.id}>{b.uploaded ? `${b.title} (yours)` : b.title}</option>)}
              </select>
            </div>
            <details style={{ flex: 1, minWidth: 220 }}>
              <summary>Advanced: method and budget</summary>
              <div className="row" style={{ alignItems: "flex-end", marginTop: 8 }}>
                <div>
                  <label className="label-mono lbl" htmlFor="method">Method</label>
                  <select id="method" className="select" value={method} onChange={(e) => setMethod(e.target.value)}>{METHODS.map((m) => <option key={m}>{m}</option>)}</select>
                </div>
                <div>
                  <label className="label-mono lbl" htmlFor="budget">Token budget</label>
                  <select id="budget" className="select" value={budget} onChange={(e) => setBudget(e.target.value as Budget)}>{["2k", "4k", "8k"].map((m) => <option key={m}>{m}</option>)}</select>
                </div>
                <label className="check"><input type="checkbox" checked={compare} onChange={(e) => setCompare(e.target.checked)} /> Compare with</label>
                <div>
                  <label className="label-mono lbl" htmlFor="method2">Second method</label>
                  <select id="method2" className="select" value={method2} disabled={!compare} onChange={(e) => setMethod2(e.target.value)}>{METHODS.map((m) => <option key={m}>{m}</option>)}</select>
                </div>
              </div>
            </details>
            <button className="btn" type="button" onClick={() => setQ(EXAMPLE)}>Use an example</button>
            <button className="btn primary" type="submit" disabled={!q.trim() || emptyLibrary}>Ask</button>
          </div>
        </form>
      </Panel>

      {runs.length > 0 && (
        <div className={`cmp${runs.length > 1 ? " two" : ""}`}>
          {runs.map((r, i) => <AskRun key={`${i}-${r.label}-${r.req.question}`} req={r.req} label={r.label} />)}
        </div>
      )}
    </div>
  );
}
