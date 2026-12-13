"use client";
import { useQuery } from "@tanstack/react-query";
import { createColumnHelper, flexRender, getCoreRowModel, getSortedRowModel, useReactTable, type SortingState } from "@tanstack/react-table";
import Link from "next/link";
import { useCallback, useMemo, useState } from "react";
import EChart, { type ChartCtx } from "@/components/EChart";
import DataTable from "@/components/ui/DataTable";
import EmptyState from "@/components/ui/EmptyState";
import ErrorNote from "@/components/ui/ErrorNote";
import PageHeader from "@/components/ui/PageHeader";
import Panel from "@/components/ui/Panel";
import Sheet from "@/components/ui/Sheet";
import { SkeletonRows } from "@/components/ui/Skeleton";
import Stat from "@/components/ui/Stat";
import { api } from "@/lib/api";
import type { LbCell, LbRow, QResult } from "@/lib/types";
import "./eval.css";

const fmt = (title: string, c: LbCell | null | undefined) => {
  if (!c) return "n/a";
  if (title.includes("latency")) return c.mean.toFixed(0);
  if (title.startsWith("$")) return `$${c.mean.toFixed(2)}`;
  return c.lo != null ? `${c.mean.toFixed(3)} (${c.lo.toFixed(3)}-${c.hi!.toFixed(3)})` : c.mean.toFixed(3);
};
// The interval goes on its own line so the table fits at 1440 px instead of scrolling sideways.
const cellView = (title: string, c: LbCell | null | undefined) =>
  c && c.lo != null && !title.includes("latency") && !title.startsWith("$")
    ? <>{c.mean.toFixed(3)}<span className="lb-ci">{c.lo.toFixed(3)}-{c.hi!.toFixed(3)}</span></>
    : fmt(title, c);
const q = (a: number[], p: number) => { const s = [...a].sort((x, y) => x - y); const i = (s.length - 1) * p; const lo = Math.floor(i); return s[lo] + (s[Math.min(lo + 1, s.length - 1)] - s[lo]) * (i - lo); };
const LABELS = ["wrong book", "right book, wrong passage", "reader error"];
const lowerIsBetter = (c: string) => c.includes("latency") || c.startsWith("$");

export default function Leaderboard() {
  const [budget, setBudget] = useState("4k");
  const lb = useQuery({ queryKey: ["lb", budget], queryFn: () => api.leaderboard(budget) });
  const [sorting, setSorting] = useState<SortingState>([]);
  const [hl, setHl] = useState<string | null>(null);   // table row clicked: its point is highlighted in the latency chart
  const [stageMethod, setStageMethod] = useState("two-stage-dos");
  const rows = useMemo(() => lb.data?.rows ?? [], [lb.data]);
  const cols = useMemo(() => lb.data?.columns ?? [], [lb.data]);

  const rankOf = useMemo(() => {   // rank by NarrativeQA F1, best first (the oracle counts: it is a row in the table)
    const f = (r: LbRow) => r.cells["NarrativeQA F1"]?.mean ?? 0;
    return new Map([...rows].sort((a, b) => f(b) - f(a)).map((r, i) => [r.method, i + 1]));
  }, [rows]);
  const columns = useMemo(() => {
    const h = createColumnHelper<LbRow>();
    return [
      h.accessor((r) => rankOf.get(r.method) ?? null, { id: "rank", header: "Rank", cell: (i) => `#${i.getValue()}`, sortUndefined: "last" }),
      h.accessor("method", { header: "Method" }),
      ...cols.map((c) => h.accessor((r) => r.cells[c]?.mean ?? null, { id: c, header: c, cell: (i) => cellView(c, i.row.original.cells[c]), sortUndefined: "last" })),
    ];
  }, [cols, rankOf]);
  const table = useReactTable({ data: rows, columns, state: { sorting }, sortDescFirst: false, onSortingChange: setSorting, getCoreRowModel: getCoreRowModel(), getSortedRowModel: getSortedRowModel() });

  const f1 = (r: LbRow) => r.cells["NarrativeQA F1"]?.mean ?? 0;
  const best = [...rows].filter((r) => r.method !== "oracle-book").sort((a, b) => f1(b) - f1(a))[0];
  const oracle = rows.find((r) => r.method === "oracle-book");
  // neutrals for every method; the accent only for the highlighted (best non-oracle) one
  const colour = (c: ChartCtx, method: string, i: number) => (method === best?.method ? c.accent : c.neutrals[i % c.neutrals.length]);

  const recall = useCallback((c: ChartCtx) => {
    const ks = Object.keys(rows[0]?.recall_curve ?? {});
    return {
      tooltip: { trigger: "axis" }, legend: { bottom: 0, textStyle: { color: c.ink2 }, inactiveColor: c.border }, grid: { left: 48, right: 16, top: 24, bottom: 84 },
      xAxis: { type: "category", data: ks, name: "k", nameLocation: "middle", nameGap: 26, axisLine: { lineStyle: { color: c.border } }, axisLabel: { color: c.ink2 } },
      yAxis: { type: "value", min: 0, max: 1, name: "recall proxy", axisLabel: { color: c.ink2 }, splitLine: { lineStyle: { color: c.grid } } },
      series: rows.map((r, i) => {
        const hi = r.method === best?.method;
        return { name: r.method, type: "line", symbolSize: hi ? 8 : 5, z: hi ? 5 : 2, data: ks.map((k) => r.recall_curve?.[k] ?? null),
          itemStyle: { color: colour(c, r.method, i) }, lineStyle: { color: colour(c, r.method, i), width: hi ? 3 : 1.5, type: r.method === "oracle-book" ? "dashed" : "solid", opacity: hi ? 1 : 0.8 } };
      }),
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rows, best?.method]);

  const scatter = useCallback((c: ChartCtx) => ({
    tooltip: { formatter: (p: { data: [number, number, string] }) => `${p.data[2]}<br/>p50 ${p.data[0].toFixed(0)} ms, F1 ${p.data[1].toFixed(3)}` }, grid: { left: 52, right: 90, top: 16, bottom: 44 },
    xAxis: { type: "value", name: "p50 latency (ms)", nameLocation: "middle", nameGap: 28, scale: true, axisLabel: { color: c.ink2 }, splitLine: { lineStyle: { color: c.grid } } },
    yAxis: { type: "value", name: "NarrativeQA F1", scale: true, axisLabel: { color: c.ink2 }, splitLine: { lineStyle: { color: c.grid } } },
    series: rows.filter((r) => r.cells["NarrativeQA F1"] && r.cells["p50 latency (ms)"]).map((r, i) => { const on = r.method === (hl ?? best?.method); return ({ type: "scatter", symbolSize: on ? 16 : 11, itemStyle: { color: on ? c.accent : c.neutrals[i % c.neutrals.length] },
      label: { show: true, formatter: r.method, position: "right", color: on ? c.ink : c.ink2, fontSize: 11 },
      data: [[r.cells["p50 latency (ms)"]?.mean ?? 0, f1(r), r.method]] }); }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }), [rows, best?.method, hl]);

  const stageRow = rows.find((r) => r.method === stageMethod);
  const box = useCallback((c: ChartCtx) => {
    const names = Object.keys(stageRow?.stages ?? {});
    const data = names.map((n) => { const s = stageRow!.stages![n]; return [Math.min(...s), q(s, 0.25), q(s, 0.5), q(s, 0.75), Math.max(...s)]; });
    return {
      tooltip: { trigger: "item" }, grid: { left: 60, right: 16, top: 16, bottom: 36 },
      xAxis: { type: "category", data: names, axisLabel: { color: c.ink2 }, axisLine: { lineStyle: { color: c.border } } }, yAxis: { type: "value", name: "ms", axisLabel: { color: c.ink2 }, splitLine: { lineStyle: { color: c.grid } } },
      series: [{ type: "boxplot", data, itemStyle: { color: "transparent", borderColor: stageMethod === best?.method ? c.accent : c.neutrals[1], borderWidth: 2 } }],
    };
  }, [stageRow, stageMethod, best?.method]);

  // failure explorer
  const [fMethod, setFMethod] = useState("two-stage-dos");
  const [label, setLabel] = useState("");
  const [open, setOpen] = useState<QResult | null>(null);
  const [showAll, setShowAll] = useState(false);
  const runId = rows.find((r) => r.method === fMethod)?.runs.narrativeqa;
  const fails = useQuery({ queryKey: ["fails", runId, label], queryFn: () => api.run(runId!, 0, 200, label || undefined), enabled: !!runId });
  const failRows = (fails.data?.results ?? []).filter((r) => (label ? true : r.label !== null));
  const closeTrace = useCallback(() => setOpen(null), []);

  const header = <PageHeader title="Leaderboard" description="Methods are compared at equal token budgets. Cells show the mean and a 95% bootstrap interval. Cost is the CLI's equivalent cost, not a bill. Recall is a proxy: a reference answer appears in the retrieved text." />;
  if (lb.isError) return <div className="stack">{header}<ErrorNote error={lb.error} what="The leaderboard did not load" /></div>;
  if (lb.isPending) return <div className="stack">{header}<Panel label="Leaderboard"><SkeletonRows n={6} /></Panel></div>;
  if (rows.length === 0) {
    return (
      <div className="stack">{header}
        <EmptyState label="No evaluation runs yet" action={<Link href="/about" className="btn sm">How evaluation works</Link>}>
          The leaderboard fills in once an evaluation run has finished. Nothing has been scored yet, so there is nothing to rank.
        </EmptyState>
      </div>
    );
  }

  const bestCost = best?.cells["$ per 1k questions (equiv.)"];
  return (
    <div className="stack">
      {header}
      <div className="row">
        <div><label className="label-mono lbl" htmlFor="lb-budget">Token budget</label>
          <select id="lb-budget" className="select" value={budget} onChange={(e) => setBudget(e.target.value)}>{["2k", "4k", "8k"].map((b) => <option key={b}>{b}</option>)}</select></div>
        <div className="only-m"><label className="label-mono lbl" htmlFor="lb-sort">Sort methods by</label>
          <select id="lb-sort" className="select" value={sorting[0]?.id ?? ""} onChange={(e) => setSorting(e.target.value ? [{ id: e.target.value, desc: !lowerIsBetter(e.target.value) && e.target.value !== "method" }] : [])}>
            <option value="">Default order</option><option value="method">Method</option>{cols.map((c) => <option key={c} value={c}>{c}</option>)}</select></div>
        {budget !== "4k" && <span className="muted">Reader metrics exist at 4k only; other budgets are retrieval-only in the real data.</span>}
      </div>

      <div className="lb-headline" data-testid="headline">
        <Stat label="Top system" value={best ? f1(best).toFixed(3) : "n/a"} caption={best ? `${best.method}, NarrativeQA F1 at ${budget}${oracle ? `, ${(f1(oracle) - f1(best)).toFixed(3)} below the oracle` : ""}` : ""} />
        <Stat label="Book routing @5" value={best?.cells["Book routing @5"] ? best.cells["Book routing @5"]!.mean.toFixed(3) : "n/a"} caption={best ? `best non-oracle method: ${best.method}` : ""} />
        <Stat label="Median latency" value={best?.cells["p50 latency (ms)"] ? best.cells["p50 latency (ms)"]!.mean.toFixed(0) : "n/a"} unit=" ms" caption={bestCost ? `p50 for the top system, $${bestCost.mean.toFixed(2)} per 1k questions equiv.` : "p50 for the top system"} />
        <Stat label="Evaluated queries" value={best?.cells["NarrativeQA F1"]?.n ?? "n/a"} caption="NarrativeQA questions scored for the top system" />
      </div>

      <Panel label="Retrieval methods" flush action={<span className="label-mono">Click a header to sort · click a row to highlight it in the chart</span>}>
        <div className="cards-m">
          <DataTable caption={`Methods by metric at the ${budget} budget. Column headers sort.`} sticky testId="lb-table">
            <thead>{table.getHeaderGroups().map((hg) => (
              <tr key={hg.id}>{hg.headers.map((h, i) => {
                const s = h.column.getIsSorted();
                return <th key={h.id} scope="col" className={i > 1 ? "r" : undefined} aria-sort={s === "asc" ? "ascending" : s === "desc" ? "descending" : "none"}>
                  <button onClick={h.column.getToggleSortingHandler()}>{flexRender(h.column.columnDef.header, h.getContext())}{s === "asc" ? " ▲" : s === "desc" ? " ▼" : ""}</button></th>;
              })}</tr>))}
            </thead>
            <tbody>{table.getRowModel().rows.map((r) => (
              <tr key={r.id} data-method={r.original.method} data-hl={hl === r.original.method} tabIndex={0} aria-label={`${r.original.method}: highlight in the latency chart`} onClick={() => setHl(hl === r.original.method ? null : r.original.method)}
                onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setHl(hl === r.original.method ? null : r.original.method); } }}>
                {r.getVisibleCells().map((c, i) => <td key={c.id} className={i === 1 ? "m-title" : i ? "r" : "rk"} data-label={i === 1 ? undefined : String(c.column.columnDef.header)}>{flexRender(c.column.columnDef.cell, c.getContext())}</td>)}</tr>))}
            </tbody>
          </DataTable>
        </div>
      </Panel>

      <div className="grid cols-auto">
        <Panel label="Recall proxy at k"><EChart build={recall} label="Line chart: recall proxy at k for each method" /></Panel>
        <Panel label="Latency against quality" action={<span className="label-mono">{hl ? `highlighted: ${hl}` : "click a table row to highlight"}</span>}><EChart build={scatter} label="Scatter: p50 latency in milliseconds against NarrativeQA F1 for each method" /></Panel>
        <Panel label="Latency by stage" action={
          <select aria-label="Method for latency chart" className="select" value={stageMethod} onChange={(e) => setStageMethod(e.target.value)}>{rows.map((r) => <option key={r.method}>{r.method}</option>)}</select>}>
          {stageRow?.stages ? <EChart build={box} label={`Box plot: latency in milliseconds per stage for ${stageMethod}`} /> : <EmptyState label="No timings">This method has no per-stage latency recorded.</EmptyState>}
        </Panel>
      </div>

      <Panel label="Failure explorer" flush action={<span className="label-mono" role="status" data-testid="fail-count">{failRows.length} questions</span>}>
        <div className="row" style={{ padding: 16, borderBottom: "1px solid var(--border)" }}>
          <div><label className="label-mono lbl" htmlFor="f-method">Method</label>
            <select id="f-method" className="select" value={fMethod} onChange={(e) => { setFMethod(e.target.value); setOpen(null); }}>{rows.map((r) => <option key={r.method}>{r.method}</option>)}</select></div>
          <div><label className="label-mono lbl" htmlFor="f-label">Failure type</label>
            <select id="f-label" className="select" value={label} onChange={(e) => { setLabel(e.target.value); setOpen(null); }}>
              <option value="">All failures</option>{LABELS.map((l) => <option key={l}>{l}</option>)}</select></div>
        </div>
        {fails.isError && <div style={{ padding: 16 }}><ErrorNote error={fails.error} what="The failures did not load" /></div>}
        {fails.isSuccess && failRows.length === 0 && <div style={{ padding: 16 }}><EmptyState label="No failures">No failed questions match this method and failure type.</EmptyState></div>}
        <div className="cards-m">
          <DataTable caption="Failed questions" testId="fail-table">
            <thead><tr><th scope="col">Question</th><th scope="col">Failure</th><th scope="col" className="r">F1</th><th scope="col">Trace</th></tr></thead>
            <tbody>{failRows.slice(0, showAll ? undefined : 25).map((r) => (
              <tr key={r.qid} data-label={r.label}>
                <td className="wrap m-title">{r.question}</td><td data-label="Failure"><span className="tag">{r.label}</span></td><td className="r" data-label="F1">{r.f1?.toFixed(2) ?? "n/a"}</td>
                <td><button className="btn sm" onClick={() => setOpen(r)}>Open<span className="sr-only"> trace for {r.qid}</span></button></td>
              </tr>))}
            </tbody>
          </DataTable>
        </div>
        {!showAll && failRows.length > 25 && <div style={{ padding: 16 }}><button className="btn" onClick={() => setShowAll(true)}>Show all {failRows.length} questions</button></div>}
      </Panel>

      <Sheet open={!!open} onClose={closeTrace} title={open ? `Trace for ${open.qid}` : "Trace"}>
        {open && <Trace r={open} method={fMethod} />}
      </Sheet>
    </div>
  );
}

/** The path one failed question took, step by step, from the run's saved result. */
function Trace({ r, method }: { r: QResult; method: string }) {
  const yes = (b: boolean | null) => (b === null ? "n/a" : b ? "yes" : "no");
  return (
    <div className="trace" data-testid="trace">
      <p style={{ marginTop: 0 }}>{r.question}</p>
      <p><span className="tag">{r.label}</span> <span className="muted">{method}</span></p>
      <ol className="trace-steps">
        <li><h3>1. Route to books</h3>
          <dl className="dl">
            <dt className="label-mono">Gold book</dt><dd>PG {r.gold_gutenberg_id}</dd>
            <dt className="label-mono">Routed books</dt><dd>{r.routed_gids.map((g) => `PG ${g}`).join(", ")}</dd>
            <dt className="label-mono">Gold in top 1 / top 5</dt><dd>{yes(r.route_at1)} / {yes(r.route_at5)}</dd>
          </dl></li>
        <li><h3>2. Retrieve passages</h3>
          <dl className="dl">
            <dt className="label-mono">Gold text retrieved</dt><dd>{yes(r.recall)}</dd>
            <dt className="label-mono">Evidence</dt><dd>{r.evidence_ids.join(", ")}</dd>
          </dl></li>
        <li><h3>3. Read and answer</h3>
          <dl className="dl">
            <dt className="label-mono">Answer</dt><dd>{r.answer}</dd>
            <dt className="label-mono">F1</dt><dd>{r.f1?.toFixed(2) ?? "n/a"}</dd>
            <dt className="label-mono">Cost</dt><dd>{r.latency_ms.toFixed(0)} ms, {r.tokens_in} in / {r.tokens_out} out, ${r.cost_usd_equiv.toFixed(4)} equiv.</dd>
          </dl></li>
      </ol>
    </div>
  );
}
