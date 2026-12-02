"use client";
import { LinearInterpolator, OrbitView, OrthographicView } from "@deck.gl/core";
import { LineLayer, ScatterplotLayer } from "@deck.gl/layers";
import DeckGL from "@deck.gl/react";
import { useEffect, useMemo, useRef, useState } from "react";
import type { Galaxy, GalaxyPoint } from "@/lib/types";
import { SUBJECT_COLORS, hexToRgb } from "@/lib/palette";
import { useTheme } from "@/lib/theme";

const PALETTE = SUBJECT_COLORS.map(hexToRgb);
export const BENCH = ["", "NarrativeQA", "QuALITY"];

type View = { target: [number, number, number]; zoom: number; rotationX?: number; rotationOrbit?: number; transitionDuration?: number; transitionInterpolator?: LinearInterpolator };
/** Camera buttons from the page: n changes on every press so the same op can repeat. */
export type CamCmd = { n: number; op: "in" | "out" | "reset" } | null;

// ponytail: the API only has the 2D UMAP, so the 3D depth is derived (a layer per subject plus a stable jitter from the id).
// Swap for a real third UMAP axis if the backend ever ships one.
const depth = (p: GalaxyPoint, n: number) => (p.s / Math.max(1, n - 1) - 0.5) * 6 + ((Math.sin(p.id * 12.9898) * 43758.5453) % 1) * 0.8;

export default function GalaxyView({ data, query, bench, subject, mode, focusIds, onHover, selectedId, neighbourIds, onSelect, cam }: {
  data: Galaxy; query: string; bench: { nqa: boolean; quality: boolean }; subject: number | null; mode: "2d" | "3d";
  focusIds: number[] | null; onHover?: (p: GalaxyPoint | null) => void;
  selectedId?: number | null; neighbourIds?: number[]; onSelect?: (id: number | null) => void; cam?: CamCmd;
}) {
  const theme = useTheme();
  const wrap = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 800, h: 560 });
  const [sized, setSized] = useState(false);
  const [view, setView] = useState<View>({ target: [0, 0, 0], zoom: 4.5 });
  const [hover, setHover] = useState<{ p: GalaxyPoint; x: number; y: number } | null>(null);
  const dark = theme === "dark";
  const lerp = useMemo(() => new LinearInterpolator(mode === "3d" ? ["target", "zoom", "rotationX", "rotationOrbit"] : ["target", "zoom"]), [mode]);
  const nSub = data.subjects.length;
  const z = (p: GalaxyPoint) => (mode === "3d" ? depth(p, nSub) : 0);

  useEffect(() => {
    if (!wrap.current) return;
    const ro = new ResizeObserver(([e]) => { setSize({ w: e.contentRect.width, h: e.contentRect.height }); setSized(true); });
    ro.observe(wrap.current);
    return () => ro.disconnect();
  }, []);

  const needle = query.trim().toLowerCase();
  const matches = useMemo(() => (needle ? data.points.filter((p) => `${p.t} ${p.a}`.toLowerCase().includes(needle)) : []), [data, needle]);
  const matchSet = useMemo(() => new Set(matches.map((m) => m.id)), [matches]);
  const byId = useMemo(() => new Map(data.points.map((p) => [p.id, p])), [data]);

  // Camera: fly to fit the focused points (search matches or one picked result); refit when the mode changes.
  const fit = () => {
    const pts = focusIds ? (focusIds.map((id) => byId.get(id)).filter(Boolean) as GalaxyPoint[]) : data.points;
    if (!pts.length) return;
    const xs = pts.map((m) => m.x), ys = pts.map((m) => -m.y), zs = pts.map(z);
    const mid = (a: number[]) => (Math.min(...a) + Math.max(...a)) / 2;
    const span = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys), 2) * 1.4;
    const animate = !!focusIds && !matchMedia("(prefers-reduced-motion: reduce)").matches;
    setView((v) => ({
      target: [mid(xs), mid(ys), mid(zs)], zoom: Math.min(8, Math.log2(Math.min(size.w, size.h) / span)),
      ...(mode === "3d" ? { rotationX: v.rotationX ?? 35, rotationOrbit: v.rotationOrbit ?? -25 } : {}),
      transitionDuration: animate ? 700 : 0, transitionInterpolator: lerp,
    }));
  };
  useEffect(() => {
    if (sized) fit();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focusIds, mode, data, sized]);
  useEffect(() => {   // + zoom, - zoom, reset camera
    if (!cam) return;
    if (cam.op === "reset") { fit(); return; }
    setView((v) => ({ ...v, zoom: v.zoom + (cam.op === "in" ? 0.7 : -0.7), transitionDuration: matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 200, transitionInterpolator: lerp }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cam]);

  const benchOn = (p: GalaxyPoint) => (p.b === 1 && bench.nqa) || (p.b === 2 && bench.quality);
  const anyBench = bench.nqa || bench.quality;
  const trig = [needle, bench.nqa, bench.quality, subject];
  const sel = selectedId != null ? byId.get(selectedId) : undefined;
  const links = useMemo(() => (sel ? (neighbourIds ?? []).map((id) => byId.get(id)).filter(Boolean) as GalaxyPoint[] : []), [sel, neighbourIds, byId]);
  const ink: [number, number, number, number] = dark ? [236, 230, 218, 255] : [26, 26, 28, 255];
  const layers = [
    new ScatterplotLayer<GalaxyPoint>({
      id: "books", data: data.points, pickable: true, radiusUnits: "pixels", stroked: true, lineWidthUnits: "pixels",
      getPosition: (p) => [p.x, -p.y, z(p)], // y flipped so north is up
      getRadius: (p) => (matchSet.has(p.id) ? 7 : benchOn(p) ? 5 : 2.5),
      getFillColor: (p) => {
        const c = PALETTE[p.s % PALETTE.length];
        const dim = (needle && !matchSet.has(p.id)) || (anyBench && !benchOn(p)) || (subject !== null && p.s !== subject);
        return [...c, dim ? 40 : 220] as [number, number, number, number];
      },
      getLineColor: (p) => (matchSet.has(p.id) || benchOn(p) ? (dark ? [255, 255, 255, 255] : [20, 20, 20, 255]) : [0, 0, 0, 0]),
      getLineWidth: 1.5,
      updateTriggers: { getPosition: [mode], getRadius: trig, getFillColor: trig, getLineColor: [...trig, dark] },
      transitions: { getRadius: 300, getFillColor: 300 },
    }),
    ...(sel ? [
      new LineLayer<GalaxyPoint>({   // the three nearest neighbours on the map (distance in the UMAP layout)
        id: "nn", data: links, getSourcePosition: () => [sel.x, -sel.y, z(sel)], getTargetPosition: (p) => [p.x, -p.y, z(p)],
        getColor: ink, getWidth: 1.5, widthUnits: "pixels", updateTriggers: { getSourcePosition: [mode, sel.id], getTargetPosition: [mode] },
      }),
      new ScatterplotLayer<GalaxyPoint>({
        id: "sel", data: [sel, ...links], radiusUnits: "pixels", stroked: true, filled: false, lineWidthUnits: "pixels",
        getPosition: (p) => [p.x, -p.y, z(p)], getRadius: (p) => (p.id === sel.id ? 11 : 7), getLineColor: ink, getLineWidth: 2,
        updateTriggers: { getPosition: [mode] },
      }),
    ] : []),
  ];

  const views = useMemo(() => (mode === "3d" ? new OrbitView({ id: "orbit", orbitAxis: "Z" }) : new OrthographicView({ id: "ortho" })), [mode]);
  const camAttr = `${view.target[0].toFixed(1)},${view.target[1].toFixed(1)},${view.zoom.toFixed(2)}`;

  return (
    <div ref={wrap} className="gx-canvas" data-testid="galaxy" data-points={data.points.length} data-matches={matches.length} data-mode={mode} data-camera={camAttr} data-selected={selectedId ?? ""}>
      <DeckGL
        views={views}
        viewState={view}
        onViewStateChange={({ viewState }) => {
          const { transitionDuration: _d, transitionInterpolator: _i, ...v } = viewState as View; void _d; void _i;
          setView(v as View);
        }}
        controller={{ doubleClickZoom: true }}
        layers={layers}
        width={size.w} height={size.h}
        getCursor={({ isHovering }) => (isHovering ? "pointer" : "grab")}
        onHover={(i) => { const p = i.object && i.layer?.id === "books" ? (i.object as GalaxyPoint) : null; setHover(p ? { p, x: i.x, y: i.y } : null); onHover?.(p); }}
        onClick={(i) => { if (i.object && i.layer?.id === "books") onSelect?.((i.object as GalaxyPoint).id); }}
      />
      {hover && <div className="gx-tip" style={{ left: Math.min(hover.x + 12, size.w - 220), top: hover.y + 12 }} role="tooltip" data-testid="gx-tip"><strong>{hover.p.t}</strong><br />{hover.p.a}{hover.p.b ? ` / ${BENCH[hover.p.b]}` : ""}</div>}
    </div>
  );
}
