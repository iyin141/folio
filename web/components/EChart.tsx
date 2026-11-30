"use client";
import * as echarts from "echarts/core";
import { BarChart, BoxplotChart, LineChart, ScatterChart } from "echarts/charts";
import { GridComponent, LegendComponent, MarkLineComponent, TooltipComponent } from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import { useEffect, useRef, useState } from "react";

echarts.use([BarChart, BoxplotChart, LineChart, ScatterChart, GridComponent, LegendComponent, MarkLineComponent, TooltipComponent, CanvasRenderer]);

const LIGHT = ["#1d1a16", "#a8450f", "#2f6f8f", "#6a8a3a", "#8a5a9a", "#b8902a", "#c0587a", "#7a7a7a"];
const DARK = ["#efe7d6", "#e8884a", "#6fb4d4", "#a3c76a", "#c79ad6", "#e0be5a", "#e285a5", "#a8a8a8"];

export function useTheme() {
  const [t, setT] = useState("light");
  useEffect(() => {
    const read = () => setT(document.documentElement.dataset.theme ?? "light");
    read();
    const mo = new MutationObserver(read);
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => mo.disconnect();
  }, []);
  return t;
}

/** `build` receives the theme palette and returns an ECharts option. `label` is the accessible name. */
export default function EChart({ build, label, height = 320 }: { build: (c: { palette: string[]; ink: string; muted: string; line: string }) => echarts.EChartsCoreOption; label: string; height?: number }) {
  const el = useRef<HTMLDivElement>(null);
  const theme = useTheme();
  useEffect(() => {
    if (!el.current) return;
    const chart = echarts.init(el.current, undefined, { renderer: "canvas" });
    const dark = theme === "dark";
    const cs = getComputedStyle(document.documentElement);
    const ink = cs.getPropertyValue("--ink").trim(), muted = cs.getPropertyValue("--muted").trim(), line = cs.getPropertyValue("--line").trim();
    const opt = build({ palette: dark ? DARK : LIGHT, ink, muted, line }) as Record<string, unknown>;
    chart.setOption({ backgroundColor: "transparent", textStyle: { color: ink, fontFamily: "system-ui, sans-serif" }, animation: !matchMedia("(prefers-reduced-motion: reduce)").matches, ...opt });
    const ro = new ResizeObserver(() => chart.resize());
    ro.observe(el.current);
    return () => { ro.disconnect(); chart.dispose(); };
  }, [build, theme]);
  return <div ref={el} role="img" aria-label={label} className="chart" style={{ height }} />;
}
