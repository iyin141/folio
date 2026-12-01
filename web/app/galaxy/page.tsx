"use client";
import { useQuery } from "@tanstack/react-query";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useState } from "react";
import EmptyState from "@/components/ui/EmptyState";
import ErrorNote from "@/components/ui/ErrorNote";
import PageHeader from "@/components/ui/PageHeader";
import Panel from "@/components/ui/Panel";
import Skeleton from "@/components/ui/Skeleton";
import { api } from "@/lib/api";
import { SUBJECT_COLORS as COLORS } from "@/lib/palette";
import { useTheme } from "@/lib/theme";
import type { Galaxy } from "@/lib/types";

const GalaxyView = dynamic(() => import("@/components/GalaxyView"), { ssr: false, loading: () => <div className="galaxy-wrap"><Skeleton h={560} /></div> });

function hasWebGL() {
  try { return !!document.createElement("canvas").getContext("webgl2"); } catch { return false; }
}

/** A flat picture of the same points, for phones and browsers without WebGL. */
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
  return src ? <img className="galaxy-static" src={src} alt={`Map of ${data.points.length} books clustered by subject. Open this page on a larger screen to explore it.`} data-testid="galaxy-static" /> : null;
}

export default function GalaxyPage() {
  const gx = useQuery({ queryKey: ["galaxy"], queryFn: api.galaxy });
  const [q, setQ] = useState("");
  const [nqa, setNqa] = useState(false);
  const [quality, setQuality] = useState(false);
  const [mode, setMode] = useState<"pending" | "gl" | "static">("pending");
  useEffect(() => { setMode(matchMedia("(max-width: 640px)").matches || !hasWebGL() ? "static" : "gl"); }, []);
  const empty = gx.isSuccess && gx.data.points.length === 0;

  return (
    <div className="stack">
      <PageHeader title="Library galaxy" description="Every book as a point, placed by a UMAP of its vector and coloured by subject. Hover for a title, click to open it. Switch on a benchmark to see how its books hide among the distractors." />
      {gx.isError && <ErrorNote error={gx.error} what="The galaxy did not load" />}
      {empty && (
        <EmptyState label="Nothing to map yet" action={<Link href="/about" className="btn sm">How books get added</Link>}>
          The galaxy plots one point per book, and the library has none yet. It fills in after books are ingested and embedded.
        </EmptyState>
      )}
      {gx.isPending && <Panel label="Galaxy"><Skeleton h={320} /></Panel>}
      {gx.data && !empty && (
        <>
          <Panel label="Filters">
            <div className="row" style={{ alignItems: "flex-end" }}>
              <div><label className="label-mono lbl" htmlFor="gq">Find a book or author</label>
                <input id="gq" type="search" className="input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="austen, moby…" /></div>
              <label className="check"><input type="checkbox" checked={nqa} onChange={(e) => setNqa(e.target.checked)} /> NarrativeQA books</label>
              <label className="check"><input type="checkbox" checked={quality} onChange={(e) => setQuality(e.target.checked)} /> QuALITY books</label>
              <span className="muted" role="status" data-testid="gx-count">{gx.data.points.length.toLocaleString()} books{q ? `, ${gx.data.points.filter((p) => `${p.t} ${p.a}`.toLowerCase().includes(q.trim().toLowerCase())).length} match` : ""}</span>
            </div>
          </Panel>
          <Panel label="Map" flush>
            {mode === "gl" && <GalaxyView data={gx.data} query={q} bench={{ nqa, quality }} />}
            {mode === "static" && <StaticGalaxy data={gx.data} />}
          </Panel>
          <div className="legend" aria-label="Subject colours">
            {gx.data.subjects.map((s, i) => <span key={s}><i style={{ background: COLORS[i % COLORS.length] }} />{s}</span>)}
          </div>
        </>
      )}
    </div>
  );
}
