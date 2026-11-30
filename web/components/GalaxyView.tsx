"use client";
import { OrthographicView } from "@deck.gl/core";
import { ScatterplotLayer } from "@deck.gl/layers";
import DeckGL from "@deck.gl/react";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import type { Galaxy, GalaxyPoint } from "@/lib/types";
import { useTheme } from "./EChart";

const PALETTE: [number, number, number][] = [
  [168, 69, 15], [90, 60, 130], [47, 111, 143], [60, 140, 90], [185, 145, 40], [192, 88, 122],
  [110, 110, 110], [210, 120, 60], [70, 90, 160], [140, 100, 60], [40, 130, 130], [150, 60, 60],
];
export const BENCH = ["", "NarrativeQA", "QuALITY"];

export default function GalaxyView({ data, query, bench }: { data: Galaxy; query: string; bench: { nqa: boolean; quality: boolean } }) {
  const router = useRouter();
  const theme = useTheme();
  const wrap = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 800, h: 560 });
  const [view, setView] = useState<{ target: [number, number, number]; zoom: number; transitionDuration?: number }>({ target: [0, 0, 0], zoom: 5 });
  const [hover, setHover] = useState<{ p: GalaxyPoint; x: number; y: number } | null>(null);
  const dark = theme === "dark";

  useEffect(() => {
    if (!wrap.current) return;
    const ro = new ResizeObserver(([e]) => {
      const { width: w, height: h } = e.contentRect;
      setSize({ w, h });
      setView((v) => (v.transitionDuration === undefined && v.zoom === 5 ? { ...v, zoom: Math.log2(Math.min(w, h) / 24) } : v));
    });
    ro.observe(wrap.current);
    return () => ro.disconnect();
  }, []);

  const needle = query.trim().toLowerCase();
  const matches = useMemo(() => (needle ? data.points.filter((p) => `${p.t} ${p.a}`.toLowerCase().includes(needle)) : []), [data, needle]);
  const matchSet = useMemo(() => new Set(matches.map((m) => m.id)), [matches]);

  // camera follows the search: fit the matches' bounding box
  useEffect(() => {
    if (!matches.length) return;
    const xs = matches.map((m) => m.x), ys = matches.map((m) => m.y);
    const cx = (Math.min(...xs) + Math.max(...xs)) / 2, cy = (Math.min(...ys) + Math.max(...ys)) / 2;
    const span = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys), 2) * 1.4;
    setView({ target: [cx, -cy, 0], zoom: Math.min(8, Math.log2(Math.min(size.w, size.h) / span)), transitionDuration: matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 700 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [matches]);

  const benchOn = (p: GalaxyPoint) => (p.b === 1 && bench.nqa) || (p.b === 2 && bench.quality);
  const anyBench = bench.nqa || bench.quality;
  const layers = [
    new ScatterplotLayer<GalaxyPoint>({
      id: "books", data: data.points, pickable: true, radiusUnits: "pixels", stroked: true, lineWidthUnits: "pixels",
      getPosition: (p) => [p.x, -p.y], // y flipped so north is up in the orthographic view
      getRadius: (p) => (matchSet.has(p.id) ? 7 : benchOn(p) ? 5 : 2.5),
      getFillColor: (p) => {
        const c = PALETTE[p.s % PALETTE.length];
        const dim = (needle && !matchSet.has(p.id)) || (anyBench && !benchOn(p));
        return [...c, dim ? 40 : 220] as [number, number, number, number];
      },
      getLineColor: (p) => (matchSet.has(p.id) || benchOn(p) ? (dark ? [255, 255, 255, 255] : [20, 20, 20, 255]) : [0, 0, 0, 0]),
      getLineWidth: 1.5,
      updateTriggers: { getRadius: [needle, bench.nqa, bench.quality], getFillColor: [needle, bench.nqa, bench.quality], getLineColor: [needle, bench.nqa, bench.quality, dark] },
      transitions: { getRadius: 300, getFillColor: 300 },
    }),
  ];

  return (
    <div ref={wrap} className="galaxy-wrap" data-testid="galaxy" data-points={data.points.length} data-matches={matches.length}>
      <DeckGL
        views={new OrthographicView({ id: "ortho" })}
        viewState={view}
        onViewStateChange={({ viewState }) => setView(viewState as typeof view)}
        controller={{ doubleClickZoom: true }}
        layers={layers}
        width={size.w} height={size.h}
        getCursor={({ isHovering }) => (isHovering ? "pointer" : "grab")}
        onHover={(i) => setHover(i.object ? { p: i.object as GalaxyPoint, x: i.x, y: i.y } : null)}
        onClick={(i) => { if (i.object) router.push(`/books/${(i.object as GalaxyPoint).id}`); }}
      />
      {hover && <div className="galaxy-tip" style={{ left: Math.min(hover.x + 12, size.w - 220), top: hover.y + 12 }} role="tooltip"><strong>{hover.p.t}</strong><br />{hover.p.a}{hover.p.b ? ` / ${BENCH[hover.p.b]}` : ""}</div>}
    </div>
  );
}
