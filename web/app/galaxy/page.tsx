"use client";
import { useQuery } from "@tanstack/react-query";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import type { CamCmd } from "@/components/GalaxyView";
import { initials } from "@/components/ui/Card";
import EmptyState from "@/components/ui/EmptyState";
import ErrorNote from "@/components/ui/ErrorNote";
import Skeleton from "@/components/ui/Skeleton";
import { api } from "@/lib/api";
import { SUBJECT_COLORS as COLORS } from "@/lib/palette";
import { useTheme } from "@/lib/theme";
import type { Galaxy, GalaxyPoint } from "@/lib/types";
import "./galaxy.css";

const LEGEND_TOP = 12;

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

/** The three books nearest to `id` in the map layout (not a similarity score: the API sends positions only). */
function nearest(points: GalaxyPoint[], id: number | null): GalaxyPoint[] {
  const me = points.find((p) => p.id === id);
  if (!me) return [];
  const d = (p: GalaxyPoint) => (p.x - me.x) ** 2 + (p.y - me.y) ** 2;
  return points.filter((p) => p.id !== me.id).reduce<GalaxyPoint[]>((best, p) => (best.length < 3 || d(p) < d(best[2]) ? [...best, p].sort((a, b) => d(a) - d(b)).slice(0, 3) : best), []);
}

function Inspector({ p, subjects, near, onClose }: { p: GalaxyPoint | undefined; subjects: string[]; near: GalaxyPoint[]; onClose: () => void }) {
  const detail = useQuery({ queryKey: ["book", p?.id], queryFn: () => api.book(p!.id), enabled: !!p, retry: false });
  if (!p) return <p className="muted gx-hint">Hover a dot to preview its title. Click one to lock this panel and draw its three nearest neighbours.</p>;
  return (
    <div className="gx-ins" data-testid="gx-inspector">
      <div className="row nowrap top">
        <div className="initials" aria-hidden>{initials(p.t)}</div>
        <div style={{ minWidth: 0 }}>
          <div className="label-mono">Selected node #{p.id}</div>
          <h2 className="gx-ins-title">{p.t}</h2>
          <div className="muted" style={{ fontSize: 13 }}>{p.a}</div>
        </div>
      </div>
      <dl className="gx-facts">
        <div><dt className="label-mono">Subject</dt><dd>{subjects[p.s] ?? "n/a"}</dd></div>
        <div><dt className="label-mono">Indexed chunks</dt><dd>{detail.data ? detail.data.book.n_chunks.toLocaleString() : detail.isError ? "n/a" : "..."}</dd></div>
        <div><dt className="label-mono">Nearest on the map</dt><dd>{near.length ? near.map((n) => n.t).join("; ") : "n/a"}</dd></div>
      </dl>
      <div className="row">
        <Link className="btn primary sm" href={`/?book=${p.id}`}>Ask this book →</Link>
        <Link className="btn sm" href={`/books/${p.id}`}>Open in Reader</Link>
        <button type="button" className="btn ghost sm" onClick={onClose}>Clear</button>
      </div>
    </div>
  );
}

export default function GalaxyPage() {
  const gx = useQuery({ queryKey: ["galaxy"], queryFn: api.galaxy });
  const [q, setQ] = useState("");
  const [nqa, setNqa] = useState(false);
  const [quality, setQuality] = useState(false);
  const [subject, setSubject] = useState<number | null>(null);
  const [picked, setPicked] = useState<number | null>(null);   // a search result: the camera flies to it
  const [sel, setSel] = useState<number | null>(null);          // the node locked in the inspector
  const [cam, setCam] = useState<CamCmd>(null);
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
  const near = useMemo(() => nearest(points, sel), [points, sel]);
  const nearIds = useMemo(() => near.map((n) => n.id), [near]);
  const empty = gx.isSuccess && points.length === 0;
  const subjects = useMemo(() => gx.data?.subjects ?? [], [gx.data]);
  const perSubject = useMemo(() => subjects.map((_, i) => points.filter((p) => p.s === i).length), [subjects, points]);
  // The library has several hundred subjects; the legend lists the biggest ones first and keeps the rest behind a button.
  const [allSubjects, setAllSubjects] = useState(false);
  const legend = useMemo(() => subjects.map((_, i) => i).filter((i) => perSubject[i] > 0).sort((x, y) => perSubject[y] - perSubject[x]), [subjects, perSubject]);
  const shown = allSubjects ? legend : legend.slice(0, LEGEND_TOP).concat(subject !== null && legend.indexOf(subject) >= LEGEND_TOP ? [subject] : []);
  const cap = live ? 6 : 20;
  const zoom = (op: "in" | "out" | "reset") => setCam((c) => ({ n: (c?.n ?? 0) + 1, op }));

  return (
    <div className="gx">
      {gx.isError && <ErrorNote error={gx.error} what="The galaxy did not load" />}
      {empty && (
        <EmptyState label="Nothing to map yet" action={<Link href="/about" className="btn sm">How books get added</Link>}>
          The galaxy plots one point per book, and the library has none yet. It fills in after books are ingested and embedded.
        </EmptyState>
      )}
      {gx.isPending && <div className="gx-box"><div className="gx-canvas"><Skeleton h={560} /></div></div>}
      {gx.data && !empty && (
        <>
          <section className="gx-bar" aria-label="Search and filter">
            <div>
              <h1>Library galaxy</h1>
              <p className="muted">Every book is a point, placed by a UMAP of its vector and coloured by subject. Hover for a title, click to inspect it.</p>
            </div>
            <div className="gx-find">
              <label className="label-mono" htmlFor="gq">Find a book or author</label>
              <input id="gq" type="search" className="input" value={q} onChange={(e) => { setQ(e.target.value); setPicked(null); }} placeholder={`Search ${points.length.toLocaleString()} books by title or author`} autoComplete="off" />
              <span className="muted gx-count" role="status" data-testid="gx-count">{points.length.toLocaleString()} books{q ? `, ${matches.length} ${matches.length === 1 ? "match" : "matches"} highlighted` : ""}</span>
            </div>
            {live && (
              <div className="gx-opts" role="group" aria-label="Map options">
                <div className="gx-seg" role="group" aria-label="View">
                  <button type="button" aria-pressed={dim === "2d"} onClick={() => setDim("2d")}>2D</button>
                  <button type="button" aria-pressed={dim === "3d"} onClick={() => setDim("3d")}>3D</button>
                </div>
                <label className="check"><input type="checkbox" checked={nqa} onChange={(e) => setNqa(e.target.checked)} /> NarrativeQA books</label>
                <label className="check"><input type="checkbox" checked={quality} onChange={(e) => setQuality(e.target.checked)} /> QuALITY books</label>
                {(nqa || quality) && <span className="muted gx-count" data-testid="gx-bench">{points.filter((p) => (p.b === 1 && nqa) || (p.b === 2 && quality)).length} benchmark books ({[nqa && BENCH_NAME[1], quality && BENCH_NAME[2]].filter(Boolean).join(", ")})</span>}
              </div>
            )}
            {matches.length > 0 && (
              <ul className="gx-results" aria-label="Matching books" data-testid="gx-results">
                {matches.slice(0, cap).map((m) => (
                  <li key={m.id}>
                    {live
                      ? <button type="button" aria-pressed={picked === m.id} onClick={() => { setPicked(picked === m.id ? null : m.id); setSel(picked === m.id ? null : m.id); }}><b>{m.t}</b><span>{m.a}</span></button>
                      : <Link href={`/books/${m.id}`}><b>{m.t}</b><span>{m.a}</span></Link>}
                  </li>
                ))}
                {matches.length > cap && <li className="muted gx-more">and {matches.length - cap} more</li>}
              </ul>
            )}
          </section>

          {fallback !== "pending" && (
            <div className={`gx-split${live ? "" : " flat"}`}>
              <section className="gx-stage" aria-label="Book embedding galaxy">
                <div className="gx-head">
                  <span className="label-mono">Book embedding galaxy</span>
                  <span className="label-mono">{points.length.toLocaleString()} nodes{live ? (dim === "3d" ? " · drag to orbit · scroll to zoom" : " · drag to pan · scroll to zoom") : ""}</span>
                </div>
                {live ? (
                  <div className="gx-box">
                    <GalaxyView data={gx.data} query={q} bench={{ nqa, quality }} subject={subject} mode={dim} focusIds={focusIds} selectedId={sel} neighbourIds={nearIds} onSelect={setSel} cam={cam} />
                    <div className="gx-zoom" role="group" aria-label="Camera">
                      <button type="button" onClick={() => zoom("in")}>+ Zoom</button>
                      <button type="button" onClick={() => zoom("out")}>- Zoom</button>
                      <button type="button" onClick={() => zoom("reset")}>Reset camera</button>
                    </div>
                  </div>
                ) : (
                  <div className="gx-fallback">
                    <StaticGalaxy data={gx.data} />
                    {fallback === "motion" && <button className="btn" onClick={() => setForceLive(true)}>Use the interactive map</button>}
                  </div>
                )}
                <div className="gx-legend" role="group" aria-label="Subject clusters: choose one to isolate it">
                  {shown.map((i) => (
                    <button key={subjects[i]} type="button" aria-pressed={subject === i} onClick={() => setSubject(subject === i ? null : i)} disabled={!live}>
                      <i style={{ background: COLORS[i % COLORS.length] }} />{subjects[i]} ({perSubject[i]})
                    </button>
                  ))}
                  {legend.length > LEGEND_TOP && (
                    <button type="button" className="gx-legend-more" aria-expanded={allSubjects} onClick={() => setAllSubjects(!allSubjects)} data-testid="galaxy-legend-more">
                      {allSubjects ? "Show fewer subjects" : `Show all ${legend.length} subjects`}
                    </button>
                  )}
                </div>
              </section>
              {live && (
                <aside className="gx-inspect" aria-label="Book inspector">
                  <span className="label-mono">Book inspector</span>
                  <Inspector p={points.find((p) => p.id === sel)} subjects={subjects} near={near} onClose={() => { setSel(null); setPicked(null); }} />
                </aside>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}
