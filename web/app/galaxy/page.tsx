"use client";
import { useQuery } from "@tanstack/react-query";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import EmptyState from "@/components/ui/EmptyState";
import ErrorNote from "@/components/ui/ErrorNote";
import Skeleton from "@/components/ui/Skeleton";
import { api } from "@/lib/api";
import { SUBJECT_COLORS as COLORS } from "@/lib/palette";
import { useTheme } from "@/lib/theme";
import type { Galaxy } from "@/lib/types";
import "./galaxy.css";

const GalaxyView = dynamic(() => import("@/components/GalaxyView"), { ssr: false, loading: () => <div className="gx-canvas"><Skeleton h={560} /></div> });
const BENCH_NAME = ["", "NarrativeQA", "QuALITY"];

function hasWebGL() {
  try { return !!document.createElement("canvas").getContext("webgl2"); } catch { return false; }
}

/** A flat picture of the same points, for phones, reduced motion and browsers without WebGL. */
function StaticGalaxy({ data }: { data: Galaxy }) {
  const [src, setSrc] = useState("");
  const theme = useTheme();
  useEffect(() => {
    const W = 900, H = 700, c = document.createElement("canvas");
    c.width = W; c.height = H;
    const g = c.getContext("2d")!;
    g.fillStyle = getComputedStyle(document.documentElement).getPropertyValue("--surface").trim() || "#1C1D22";
    g.fillRect(0, 0, W, H);
    for (const p of data.points) { g.fillStyle = COLORS[p.s % COLORS.length]; g.globalAlpha = 0.8; g.beginPath(); g.arc(W / 2 + p.x * 38, H / 2 + p.y * 38, 2.2, 0, 7); g.fill(); }
    setSrc(c.toDataURL());
  }, [data, theme]);
  return src ? <img className="gx-static" src={src} alt={`Map of ${data.points.length} books clustered by subject. Open this page on a larger screen to explore it.`} data-testid="galaxy-static" /> : null;
}

export default function GalaxyPage() {
  const gx = useQuery({ queryKey: ["galaxy"], queryFn: api.galaxy });
  const [q, setQ] = useState("");
  const [nqa, setNqa] = useState(false);
  const [quality, setQuality] = useState(false);
  const [subject, setSubject] = useState<number | null>(null);
  const [picked, setPicked] = useState<number | null>(null);
  const [dim, setDim] = useState<"2d" | "3d">("2d");
  const [fallback, setFallback] = useState<"pending" | "none" | "small" | "motion" | "nogl">("pending");
  const [forceLive, setForceLive] = useState(false);
  useEffect(() => {
    setFallback(matchMedia("(max-width: 640px)").matches ? "small" : !hasWebGL() ? "nogl" : matchMedia("(prefers-reduced-motion: reduce)").matches ? "motion" : "none");
  }, []);
  const live = fallback === "none" || (fallback === "motion" && forceLive);

  const points = useMemo(() => gx.data?.points ?? [], [gx.data]);
  const matches = useMemo(() => { const n = q.trim().toLowerCase(); return n ? points.filter((p) => `${p.t} ${p.a}`.toLowerCase().includes(n)) : []; }, [points, q]);
  const focusIds = useMemo(() => (picked !== null ? [picked] : matches.length ? matches.map((m) => m.id) : null), [picked, matches]);
  const empty = gx.isSuccess && points.length === 0;
  const subjects = gx.data?.subjects ?? [];
  const cap = live ? 6 : 20;

  const search = (
    <div className="gx-card gx-search">
      <h1>Library galaxy</h1>
      <p className="muted">Every book is a point, placed by a UMAP of its vector and coloured by subject. Hover for a title, click to open it.</p>
      <label className="label-mono" htmlFor="gq">Find a book or author</label>
      <input id="gq" type="search" className="input" value={q} onChange={(e) => { setQ(e.target.value); setPicked(null); }} placeholder="austen, moby…" autoComplete="off" />
      <span className="muted gx-count" role="status" data-testid="gx-count">{points.length.toLocaleString()} books{q ? `, ${matches.length} match` : ""}</span>
      {matches.length > 0 && (
        <ul className="gx-results" aria-label="Matching books" data-testid="gx-results">
          {matches.slice(0, cap).map((m) => (
            <li key={m.id}>
              {live
                ? <button type="button" aria-pressed={picked === m.id} onClick={() => setPicked(picked === m.id ? null : m.id)}><b>{m.t}</b><span>{m.a}</span></button>
                : <Link href={`/books/${m.id}`}><b>{m.t}</b><span>{m.a}</span></Link>}
            </li>
          ))}
          {matches.length > cap && <li className="muted gx-more">and {matches.length - cap} more</li>}
        </ul>
      )}
    </div>
  );

  return (
    <div className="gx">
      {gx.isError && <ErrorNote error={gx.error} what="The galaxy did not load" />}
      {empty && (
        <div style={{ padding: 16 }}>
          <EmptyState label="Nothing to map yet" action={<Link href="/about" className="btn sm">How books get added</Link>}>
            The galaxy plots one point per book, and the library has none yet. It fills in after books are ingested and embedded.
          </EmptyState>
        </div>
      )}
      {gx.isPending && <div className="gx-canvas"><Skeleton h={560} /></div>}
      {gx.data && !empty && (
        <>
          {live ? (
            <>
              <GalaxyView data={gx.data} query={q} bench={{ nqa, quality }} subject={subject} mode={dim} focusIds={focusIds} />
              {search}
              <div className="gx-card gx-controls" role="group" aria-label="Map options">
                <div className="gx-seg" role="group" aria-label="View">
                  <button type="button" aria-pressed={dim === "2d"} onClick={() => setDim("2d")}>2D</button>
                  <button type="button" aria-pressed={dim === "3d"} onClick={() => setDim("3d")}>3D</button>
                </div>
                <label className="check"><input type="checkbox" checked={nqa} onChange={(e) => setNqa(e.target.checked)} /> NarrativeQA books</label>
                <label className="check"><input type="checkbox" checked={quality} onChange={(e) => setQuality(e.target.checked)} /> QuALITY books</label>
                {(nqa || quality) && <span className="muted gx-count" data-testid="gx-bench">{points.filter((p) => (p.b === 1 && nqa) || (p.b === 2 && quality)).length} benchmark books ({[nqa && BENCH_NAME[1], quality && BENCH_NAME[2]].filter(Boolean).join(", ")})</span>}
              </div>
            </>
          ) : fallback !== "pending" && (
            <div className="gx-fallback">
              {search}
              <StaticGalaxy data={gx.data} />
              {fallback === "motion" && <button className="btn" onClick={() => setForceLive(true)}>Use the interactive map</button>}
            </div>
          )}
          <div className="gx-card gx-legend" role="group" aria-label="Subject colours: choose one to isolate it">
            {subjects.map((s, i) => (
              <button key={s} type="button" aria-pressed={subject === i} onClick={() => setSubject(subject === i ? null : i)} disabled={!live}>
                <i style={{ background: COLORS[i % COLORS.length] }} />{s}
              </button>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
