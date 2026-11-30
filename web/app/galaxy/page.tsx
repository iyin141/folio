"use client";
import { useQuery } from "@tanstack/react-query";
import dynamic from "next/dynamic";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { Galaxy } from "@/lib/types";

const GalaxyView = dynamic(() => import("@/components/GalaxyView"), { ssr: false, loading: () => <div className="galaxy-wrap muted" style={{ display: "grid", placeItems: "center" }}>Loading the galaxy…</div> });
const COLORS = ["#a8450f", "#5a3c82", "#2f6f8f", "#3c8c5a", "#b99128", "#c0587a", "#6e6e6e", "#d2783c", "#465aa0", "#8c643c", "#288282", "#963c3c"];

function hasWebGL() {
  try { return !!document.createElement("canvas").getContext("webgl2"); } catch { return false; }
}

/** A flat picture of the same points, for phones and browsers without WebGL. */
function StaticGalaxy({ data }: { data: Galaxy }) {
  const [src, setSrc] = useState("");
  useEffect(() => {
    const W = 900, H = 700, c = document.createElement("canvas");
    c.width = W; c.height = H;
    const g = c.getContext("2d")!;
    g.fillStyle = getComputedStyle(document.documentElement).getPropertyValue("--paper").trim() || "#fbf7ee";
    g.fillRect(0, 0, W, H);
    for (const p of data.points) { g.fillStyle = COLORS[p.s % COLORS.length]; g.globalAlpha = 0.7; g.beginPath(); g.arc(W / 2 + p.x * 38, H / 2 + p.y * 38, 2.2, 0, 7); g.fill(); }
    setSrc(c.toDataURL());
  }, [data]);
  return src ? <img className="galaxy-static" src={src} alt={`Map of ${data.points.length} books clustered by subject. Open this page on a larger screen to explore it.`} data-testid="galaxy-static" /> : null;
}

export default function GalaxyPage() {
  const gx = useQuery({ queryKey: ["galaxy"], queryFn: api.galaxy });
  const [q, setQ] = useState("");
  const [nqa, setNqa] = useState(false);
  const [quality, setQuality] = useState(false);
  const [mode, setMode] = useState<"pending" | "gl" | "static">("pending");
  useEffect(() => { setMode(matchMedia("(max-width: 640px)").matches || !hasWebGL() ? "static" : "gl"); }, []);

  return (
    <div style={{ paddingTop: 24 }}>
      <h1>Library galaxy</h1>
      <p className="muted prose">Every book as a point, placed by a UMAP of its vector and coloured by subject. Hover for a title, click to open it. Switch on a benchmark to see how its books hide among the distractors.</p>
      <div className="row" style={{ margin: "12px 0" }}>
        <div><label className="lbl" htmlFor="gq">Find a book or author</label>
          <input id="gq" type="search" className="field" value={q} onChange={(e) => setQ(e.target.value)} placeholder="austen, moby…" /></div>
        <label className="row"><input type="checkbox" checked={nqa} onChange={(e) => setNqa(e.target.checked)} /> NarrativeQA books</label>
        <label className="row"><input type="checkbox" checked={quality} onChange={(e) => setQuality(e.target.checked)} /> QuALITY books</label>
        {gx.data && <span className="muted" role="status" data-testid="gx-count">{gx.data.points.length.toLocaleString()} books{q ? `, ${gx.data.points.filter((p) => `${p.t} ${p.a}`.toLowerCase().includes(q.trim().toLowerCase())).length} match` : ""}</span>}
      </div>
      {gx.isError && <p className="err" role="alert">Could not load the galaxy: {String(gx.error)}</p>}
      {gx.data && mode === "gl" && <GalaxyView data={gx.data} query={q} bench={{ nqa, quality }} />}
      {gx.data && mode === "static" && <StaticGalaxy data={gx.data} />}
      {gx.data && (
        <div className="legend" style={{ marginTop: 10 }} aria-label="Subject colours">
          {gx.data.subjects.map((s, i) => <span key={s}><i style={{ background: COLORS[i % COLORS.length] }} />{s}</span>)}
        </div>
      )}
    </div>
  );
}
