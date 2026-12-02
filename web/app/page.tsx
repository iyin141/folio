"use client";
import { useQuery } from "@tanstack/react-query";
import dynamic from "next/dynamic";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import AskRun from "@/components/AskRun";
import Button from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import Chip from "@/components/ui/Chip";
import EmptyState from "@/components/ui/EmptyState";
import ErrorNote from "@/components/ui/ErrorNote";
import PageHeader from "@/components/ui/PageHeader";
import Panel from "@/components/ui/Panel";
import { api } from "@/lib/api";
import type { AskRequest, AskScope, Budget } from "@/lib/types";

const SoftDots = dynamic(() => import("@/components/effects/SoftDots"), { ssr: false });   // lazy; draws nothing on phones or under reduced motion

const METHODS = ["bm25", "dense", "hybrid", "hybrid-rerank", "two-stage", "two-stage-dos", "raptor", "oracle-book"];
const SCOPES: [AskScope, string][] = [["all", "Both"], ["library", "Library"], ["mine", "My uploads"]];
const EXAMPLES = [
  "Why does Elizabeth Bennet refuse Mr. Darcy's first proposal?",
  "What does Ahab want from the white whale?",
  "How does Victor Frankenstein react when the creature first opens its eyes?",
];
const EXAMPLE = EXAMPLES[0];
const PREFS = "folio-ask-prefs";   // the persistent "limit to book" pick and scope
const asBudget = (v: string | null): Budget => (v === "2k" || v === "8k" ? v : "4k");
const asScope = (v: string | null): AskScope => (v === "library" || v === "mine" ? v : "all");

export default function AskPage() {
  return <Suspense><Ask /></Suspense>;
}

function Ask() {
  const sp = useSearchParams();   // shareable: /?q=&book=&scope=&method=&cmp=&budget=
  const [q, setQ] = useState(sp.get("q") ?? "");
  const [bookId, setBookId] = useState(sp.get("book") ?? "");   // /?book=ID from My uploads
  const [scope, setScope] = useState<AskScope>(asScope(sp.get("scope")));
  const [method, setMethod] = useState(sp.get("method") ?? "two-stage");
  const [method2, setMethod2] = useState(sp.get("cmp") ?? "");   // "" = no comparison
  const [budget, setBudget] = useState<Budget>(asBudget(sp.get("budget")));
  const qRef = useRef<HTMLTextAreaElement>(null);
  const [shared, setShared] = useState<"" | "ok" | "fail">("");
  const books = useQuery({ queryKey: ["books"], queryFn: () => api.books(0, 500) });
  const emptyLibrary = books.isSuccess && books.data.total === 0;
  const visible = (books.data?.items ?? []).filter((b) => scope === "all" || (scope === "mine") === b.uploaded);
  const picked = visible.some((b) => String(b.id) === bookId) ? bookId : "";

  const mk = (question: string, m: string): AskRequest => {
    const b = picked || (books.data ? "" : bookId);   // before the list loads, trust the link
    return { question, book_id: b ? Number(b) : null, budget, scope, method: m };
  };
  const plan = (question: string) => (method2 && method2 !== method
    ? [{ req: mk(question, method), label: `${method} (${budget})` as string | undefined }, { req: mk(question, method2), label: `${method2} (${budget})` }]
    : [{ req: mk(question, method), label: undefined as string | undefined }]);
  // a shared link (?q=...) runs on load
  const [runs, setRuns] = useState<{ req: AskRequest; label?: string }[]>(() => (sp.get("q") ? plan(sp.get("q")!) : []));

  // remember the book pick and scope (a link's own values win)
  useEffect(() => {
    if (sp.get("book") || sp.get("scope")) return;
    try { const p = JSON.parse(localStorage.getItem(PREFS) ?? "{}"); if (p.scope) setScope(asScope(p.scope)); if (p.book) setBookId(String(p.book)); } catch { /* no storage */ }
  }, [sp]);
  useEffect(() => { try { localStorage.setItem(PREFS, JSON.stringify({ book: picked || bookId, scope })); } catch { /* no storage */ } }, [picked, bookId, scope]);

  useEffect(() => {   // Ctrl/Cmd+K focuses the question box (wireframe)
    const k = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); qRef.current?.focus(); } };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, []);

  const run = (text: string) => {
    const question = text.trim();
    if (!question || emptyLibrary) return;
    setRuns(plan(question));
    const u = new URLSearchParams({ q: question, scope, method, budget });
    if (picked) u.set("book", picked);
    if (method2 && method2 !== method) u.set("cmp", method2);
    history.replaceState(null, "", `/?${u}`);
  };
  const share = async () => {
    try { await navigator.clipboard.writeText(location.href); setShared("ok"); } catch { setShared("fail"); }
    setTimeout(() => setShared(""), 2500);
  };

  return (
    <div className="stack">
      <PageHeader title="Ask a library" description="Folio routes your question to the right books, pulls the passages, and shows every step, so you can check the answer against the page it came from." />
      {books.isError && <ErrorNote error={books.error} what="The book list did not load" />}
      {emptyLibrary && (
        <EmptyState label="The library is empty" action={<Button sm href="/about">How books get added</Button>}>
          No books have been ingested yet, so there is nothing to ask. Once the ingest pipeline has run, questions will route to the books it holds.
        </EmptyState>
      )}
      <Panel label="Question and scope" action={<span className="label-mono">Ctrl+K to focus</span>}>
        <form className="stack" onSubmit={(e) => { e.preventDefault(); run(q); }} aria-label="Ask a question">
          <div className="ask-input">
            <div>
              <label className="label-mono lbl" htmlFor="q">Question</label>
              <textarea id="q" ref={qRef} className="textarea" value={q} onChange={(e) => setQ(e.target.value)} placeholder={EXAMPLE} />
              <div className="muted ask-count">{q.length} chars</div>
            </div>
            <Button variant="primary" type="submit" aria-label="Ask Folio" disabled={!q.trim() || emptyLibrary}>Ask Folio →</Button>
          </div>
          <div className="scope-pills" role="group" aria-label="Current scope" data-testid="scope-pills">
            <Chip mono>{`Scope: ${picked ? "1 book" : `${scope === "all" ? "all" : scope === "library" ? "library" : "my uploads"} ${books.data ? visible.length.toLocaleString() : "..."} books`}`}</Chip>
            <Chip mono>{`Retrieval: ${method}`}</Chip>
            <Chip mono>{`Budget: ${budget}`}</Chip>
          </div>
          <div className="row ask-controls">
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
            <div>
              <label className="label-mono lbl" htmlFor="method">Method</label>
              <select id="method" className="select" value={method} onChange={(e) => setMethod(e.target.value)}>{METHODS.map((m) => <option key={m}>{m}</option>)}</select>
            </div>
            <div>
              <label className="label-mono lbl" htmlFor="method2">Compare with</label>
              <select id="method2" className="select" value={method2} onChange={(e) => setMethod2(e.target.value)}>
                <option value="">Nothing (one answer)</option>
                {METHODS.filter((m) => m !== method).map((m) => <option key={m}>{m}</option>)}
              </select>
            </div>
            <div>
              <label className="label-mono lbl" htmlFor="budget">Token budget</label>
              <select id="budget" className="select" value={budget} onChange={(e) => setBudget(e.target.value as Budget)}>{["2k", "4k", "8k"].map((m) => <option key={m}>{m}</option>)}</select>
            </div>
          </div>
          <div className="row">
            <Button variant="ghost" onClick={() => setQ(EXAMPLE)}>Use an example</Button>
            {runs.length > 0 && <Button variant="ghost" onClick={share} data-testid="copy-link">{shared === "ok" ? "Link copied" : shared === "fail" ? "Copy failed" : "Copy link to this question"}</Button>}
          </div>
        </form>
      </Panel>

      {runs.length === 0 && !emptyLibrary && (
        <section className="hero-empty" aria-label="Example questions" data-testid="examples">
          <SoftDots />
          <div className="stack hero-in">
            <span className="label-mono">Try a question</span>
            <div className="grid">
              {EXAMPLES.map((ex) => (
                <Card key={ex}><p style={{ margin: "0 0 12px" }}>{ex}</p><Button sm onClick={() => { setQ(ex); run(ex); }}>Ask this</Button></Card>
              ))}
            </div>
          </div>
        </section>
      )}

      {runs.length > 0 && (
        <div className={`cmp${runs.length > 1 ? " two" : ""}`}>
          {runs.map((r, i) => <AskRun key={`${i}-${r.label}-${r.req.question}-${r.req.method}-${r.req.book_id}`} req={r.req} label={r.label} />)}
        </div>
      )}
    </div>
  );
}
