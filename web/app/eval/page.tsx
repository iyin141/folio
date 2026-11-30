"use client";
import { useQuery } from "@tanstack/react-query";
import { createColumnHelper, flexRender, getCoreRowModel, getSortedRowModel, useReactTable, type SortingState } from "@tanstack/react-table";
import { useCallback, useMemo, useState } from "react";
import EChart from "@/components/EChart";
import { api } from "@/lib/api";
import type { LbCell, LbRow, QResult } from "@/lib/types";

const fmt = (title: string, c: LbCell | null | undefined) => {
  if (!c) return "n/a";
  if (title.includes("latency")) return c.mean.toFixed(0);
  if (title.startsWith("$")) return `$${c.mean.toFixed(2)}`;
  return c.lo != null ? `${c.mean.toFixed(3)} (${c.lo.toFixed(3)}-${c.hi!.toFixed(3)})` : c.mean.toFixed(3);
};
const q = (a: number[], p: number) => { const s = [...a].sort((x, y) => x - y); const i = (s.length - 1) * p; const lo = Math.floor(i); return s[lo] + (s[Math.min(lo + 1, s.length - 1)] - s[lo]) * (i - lo); };
const LABELS = ["wrong book", "right book, wrong passage", "reader error"];

function Leaderboard() {
  const [budget, setBudget] = useState("4k");
  const lb = useQuery({ queryKey: ["lb", budget], queryFn: () => api.leaderboard(budget) });
  const [sorting, setSorting] = useState<SortingState>([]);
  const [stageMethod, setStageMethod] = useState("two-stage-dos");
  const rows = lb.data?.rows ?? [];
  const cols = lb.data?.columns ?? [];

  const columns = useMemo(() => {
    const h = createColumnHelper<LbRow>();
    return [
      h.accessor("method", { header: "Method" }),
      ...cols.map((c) => h.accessor((r) => r.cells[c]?.mean ?? null, { id: c, header: c, cell: (i) => fmt(c, i.row.original.cells[c]), sortUndefined: "last" })),
    ];
  }, [cols]);
  const table = useReactTable({ data: rows, columns, state: { sorting }, sortDescFirst: false, onSortingChange: setSorting, getCoreRowModel: getCoreRowModel(), getSortedRowModel: getSortedRowModel() });

  const f1 = (r: LbRow) => r.cells["NarrativeQA F1"]?.mean ?? 0;
  const best = rows.filter((r) => r.method !== "oracle-book").sort((a, b) => f1(b) - f1(a))[0];
  const oracle = rows.find((r) => r.method === "oracle-book");

  const recall = useCallback((c: { palette: string[]; ink: string; muted: string; line: string }) => {
    const ks = Object.keys(rows[0]?.recall_curve ?? {});
    return {
      color: c.palette, tooltip: { trigger: "axis" }, legend: { bottom: 0, textStyle: { color: c.ink } }, grid: { left: 48, right: 16, top: 24, bottom: 84 },
      xAxis: { type: "category", data: ks, name: "k", nameLocation: "middle", nameGap: 26, axisLine: { lineStyle: { color: c.muted } } },
      yAxis: { type: "value", min: 0, max: 1, name: "recall proxy", splitLine: { lineStyle: { color: c.line } } },
      series: rows.map((r) => ({ name: r.method, type: "line", symbolSize: 6, data: ks.map((k) => r.recall_curve?.[k] ?? null), lineStyle: { width: r.method === "oracle-book" ? 1.5 : 2.5, type: r.method === "oracle-book" ? "dashed" : "solid" } })),
    };
  }, [rows]);

  const scatter = useCallback((c: { palette: string[]; ink: string; muted: string; line: string }) => ({
    color: c.palette, tooltip: { formatter: (p: { data: [number, number, string] }) => `${p.data[2]}<br/>$${p.data[0].toFixed(2)} per 1k, F1 ${p.data[1].toFixed(3)}` }, grid: { left: 52, right: 90, top: 16, bottom: 44 },
    xAxis: { type: "value", name: "$ per 1k questions (equivalent)", nameLocation: "middle", nameGap: 28, scale: true, splitLine: { lineStyle: { color: c.line } } },
    yAxis: { type: "value", name: "NarrativeQA F1", scale: true, splitLine: { lineStyle: { color: c.line } } },
    series: rows.map((r, i) => ({ type: "scatter", symbolSize: 14, itemStyle: { color: c.palette[i % c.palette.length] }, label: { show: true, formatter: r.method, position: "right", color: c.ink, fontSize: 11 },
      data: [[r.cells["$ per 1k questions (equiv.)"]?.mean ?? 0, f1(r), r.method]] })),
  }), [rows]);

  const stageRow = rows.find((r) => r.method === stageMethod);
  const box = useCallback((c: { palette: string[]; ink: string; muted: string; line: string }) => {
    const names = Object.keys(stageRow?.stages ?? {});
    const data = names.map((n) => { const s = stageRow!.stages![n]; return [Math.min(...s), q(s, 0.25), q(s, 0.5), q(s, 0.75), Math.max(...s)]; });
    return {
      tooltip: { trigger: "item" }, grid: { left: 60, right: 16, top: 16, bottom: 36 },
      xAxis: { type: "category", data: names }, yAxis: { type: "value", name: "ms", splitLine: { lineStyle: { color: c.line } } },
      series: [{ type: "boxplot", data, itemStyle: { color: "transparent", borderColor: c.palette[1], borderWidth: 2 } }],
    };
  }, [stageRow]);

  // failure explorer
  const [fMethod, setFMethod] = useState("two-stage-dos");
  const [label, setLabel] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const runId = rows.find((r) => r.method === fMethod)?.runs.narrativeqa;
  const fails = useQuery({ queryKey: ["fails", runId, label], queryFn: () => api.run(runId!, 0, 200, label || undefined), enabled: !!runId });
  const failRows = (fails.data?.results ?? []).filter((r) => (label ? true : r.label !== null));

  if (lb.isError) return <p className="err" role="alert">Could not load the leaderboard: {String(lb.error)}</p>;

  return (
    <div style={{ paddingTop: 24 }}>
      <h1>Leaderboard</h1>
      <p className="muted prose">Methods are compared at equal token budgets. Cells show the mean and a 95% bootstrap interval. Cost is the CLI&apos;s equivalent cost, not a bill. Recall is a proxy: a reference answer appears in the retrieved text.</p>
      <div className="row" style={{ margin: "12px 0" }}>
        <div><label className="lbl" htmlFor="lb-budget">Token budget</label>
          <select id="lb-budget" className="field" value={budget} onChange={(e) => setBudget(e.target.value)}>{["2k", "4k", "8k"].map((b) => <option key={b}>{b}</option>)}</select></div>
        {budget !== "4k" && <span className="muted">Reader metrics exist at 4k only; other budgets are retrieval-only in the real data.</span>}
      </div>

      <div className="grid cols4" data-testid="headline">
        {[
          ["Book routing @5", best?.cells["Book routing @5"] ? best.cells["Book routing @5"]!.mean.toFixed(3) : "n/a", best ? `best non-oracle method: ${best.method}` : ""],
          [`Answer F1 at ${budget}`, best ? f1(best).toFixed(3) : "n/a", best ? `${best.method}, NarrativeQA` : ""],
          ["Oracle gap", best && oracle ? `+${(f1(oracle) - f1(best)).toFixed(3)}` : "n/a", "F1 left on the table by retrieval"],
        ].map(([t, v, s]) => (
          <div key={t} className="card"><div className="catno">{t.toUpperCase()}</div><div className="stat">{v}</div><small className="muted">{s}</small></div>
        ))}
      </div>

      <h2 style={{ marginTop: 32 }}>All methods</h2>
      <div className="scroll">
        <table className="t" data-testid="lb-table">
          <caption className="sr-only">Methods by metric at the {budget} budget. Column headers sort.</caption>
          <thead>{table.getHeaderGroups().map((hg) => (
            <tr key={hg.id}>{hg.headers.map((h) => {
              const s = h.column.getIsSorted();
              return <th key={h.id} scope="col" aria-sort={s === "asc" ? "ascending" : s === "desc" ? "descending" : "none"}>
                <button onClick={h.column.getToggleSortingHandler()}>{flexRender(h.column.columnDef.header, h.getContext())}{s === "asc" ? " ▲" : s === "desc" ? " ▼" : ""}</button></th>;
            })}</tr>))}
          </thead>
          <tbody>{table.getRowModel().rows.map((r) => (
            <tr key={r.id} data-method={r.original.method}>{r.getVisibleCells().map((c) => <td key={c.id}>{flexRender(c.column.columnDef.cell, c.getContext())}</td>)}</tr>))}
          </tbody>
        </table>
      </div>

      <div className="grid cols4" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(min(340px, 100%), 1fr))", marginTop: 32 }}>
        <section className="card"><h2>Recall proxy at k</h2><EChart build={recall} label="Line chart: recall proxy at k for each method" /></section>
        <section className="card"><h2>Cost against quality</h2><EChart build={scatter} label="Scatter: dollars per 1k questions against NarrativeQA F1 for each method" /></section>
        <section className="card">
          <div className="row" style={{ justifyContent: "space-between" }}><h2>Latency by stage</h2>
            <select aria-label="Method for latency chart" className="field" value={stageMethod} onChange={(e) => setStageMethod(e.target.value)}>{rows.map((r) => <option key={r.method}>{r.method}</option>)}</select></div>
          <EChart build={box} label={`Box plot: latency in milliseconds per stage for ${stageMethod}`} />
        </section>
      </div>

      <h2 style={{ marginTop: 32 }}>Failure explorer</h2>
      <div className="row" style={{ marginBottom: 10 }}>
        <div><label className="lbl" htmlFor="f-method">Method</label>
          <select id="f-method" className="field" value={fMethod} onChange={(e) => { setFMethod(e.target.value); setOpen(null); }}>{rows.map((r) => <option key={r.method}>{r.method}</option>)}</select></div>
        <div><label className="lbl" htmlFor="f-label">Failure type</label>
          <select id="f-label" className="field" value={label} onChange={(e) => { setLabel(e.target.value); setOpen(null); }}>
            <option value="">All failures</option>{LABELS.map((l) => <option key={l}>{l}</option>)}</select></div>
        <span className="muted" role="status" data-testid="fail-count">{failRows.length} questions</span>
      </div>
      <div className="scroll">
        <table className="t" data-testid="fail-table">
          <caption className="sr-only">Failed questions</caption>
          <thead><tr><th scope="col">Question</th><th scope="col">Failure</th><th scope="col">F1</th><th scope="col">Trace</th></tr></thead>
          <tbody>{failRows.map((r) => <FailRow key={r.qid} r={r} open={open === r.qid} toggle={() => setOpen(open === r.qid ? null : r.qid)} />)}</tbody>
        </table>
      </div>
    </div>
  );
}

function FailRow({ r, open, toggle }: { r: QResult; open: boolean; toggle: () => void }) {
  return (
    <>
      <tr data-label={r.label}>
        <td className="q">{r.question}</td><td><span className="tag">{r.label}</span></td><td>{r.f1?.toFixed(2) ?? "n/a"}</td>
        <td><button className="btn" aria-expanded={open} onClick={toggle}>{open ? "Hide" : "Open"}<span className="sr-only"> trace for {r.qid}</span></button></td>
      </tr>
      {open && (
        <tr data-testid="trace"><td colSpan={4} className="q" style={{ background: "var(--bg)" }}>
          <dl style={{ display: "grid", gridTemplateColumns: "max-content 1fr", gap: "4px 14px", margin: 0 }}>
            <dt className="muted">Gold book</dt><dd style={{ margin: 0 }}>PG {r.gold_gutenberg_id}</dd>
            <dt className="muted">Routed books</dt><dd style={{ margin: 0 }}>{r.routed_gids.map((g) => `PG ${g}`).join(", ")} (route@1 {String(r.route_at1)}, route@5 {String(r.route_at5)})</dd>
            <dt className="muted">Gold text retrieved</dt><dd style={{ margin: 0 }}>{String(r.recall)}</dd>
            <dt className="muted">Answer</dt><dd style={{ margin: 0 }}>{r.answer}</dd>
            <dt className="muted">Evidence</dt><dd style={{ margin: 0 }}>{r.evidence_ids.join(", ")}</dd>
            <dt className="muted">Cost</dt><dd style={{ margin: 0 }}>{r.latency_ms.toFixed(0)} ms, {r.tokens_in} in / {r.tokens_out} out, ${r.cost_usd_equiv.toFixed(4)} equiv.</dd>
          </dl>
        </td></tr>
      )}
    </>
  );
}

export default Leaderboard;
