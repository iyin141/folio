"use client";
import * as echarts from "echarts/core";
import { BarChart, BoxplotChart, LineChart, ScatterChart } from "echarts/charts";
import { GridComponent, LegendComponent, MarkLineComponent, TooltipComponent } from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import { useEffect, useRef } from "react";
import { useTheme } from "@/lib/theme";

echarts.use([BarChart, BoxplotChart, LineChart, ScatterChart, GridComponent, LegendComponent, MarkLineComponent, TooltipComponent, CanvasRenderer]);

// Neutrals carry every series; the accent marks the one highlighted series only.
const NEUTRALS = {
  dark: ["#ECE6DA", "#B3ACA0", "#8A857A", "#D2CABA", "#6C685F", "#9A9488", "#C4BCAC", "#7B766B"],
  light: ["#1A1A1C", "#5A554B", "#8A8375", "#3A362E", "#A39C8F", "#6F695C", "#4A453B", "#B5AE9F"],
};
export interface ChartCtx { accent: string; neutrals: string[]; ink: string; ink2: string; grid: string; border: string; popover: string }

/** `build` receives the theme read from the CSS variables and returns an ECharts option. `label` is the accessible name. */
export default function EChart({ build, label, height = 320 }: { build: (c: ChartCtx) => echarts.EChartsCoreOption; label: string; height?: number }) {
  const el = useRef<HTMLDivElement>(null);
  const theme = useTheme();
  useEffect(() => {
    if (!el.current) return;
    const chart = echarts.init(el.current, undefined, { renderer: "canvas" });
    const cs = getComputedStyle(document.documentElement);
    const v = (n: string) => cs.getPropertyValue(n).trim();
    const c: ChartCtx = { accent: v("--accent"), neutrals: NEUTRALS[theme], ink: v("--ink"), ink2: v("--ink-2"), grid: v("--grid"), border: v("--border-em"), popover: v("--popover") };
    const opt = build(c) as Record<string, unknown>;
    chart.setOption({
      backgroundColor: "transparent",
      textStyle: { color: c.ink2, fontFamily: "Inter, system-ui, sans-serif" },
      animation: !matchMedia("(prefers-reduced-motion: reduce)").matches,
      ...opt,
      ...(opt.tooltip ? { tooltip: { backgroundColor: c.popover, borderColor: c.border, textStyle: { color: c.ink }, ...(opt.tooltip as object) } } : {}),
    });
    const ro = new ResizeObserver(() => chart.resize());
    ro.observe(el.current);
    return () => { ro.disconnect(); chart.dispose(); };
  }, [build, theme]);
  return <div ref={el} role="img" aria-label={label} className="chart" style={{ height }} />;
}
