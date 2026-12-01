"use client";
import { useEffect, useRef } from "react";

/** Soft empty-state background: a few slow dots drawn flat in the ink-3 token colour (no gradients).
 *  Hand-built in the spirit of React Bits' particle backgrounds (see docs/progress/V1.md). Renders nothing on phones or under reduced motion. */
export default function SoftDots() {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const cv = ref.current;
    if (!cv || matchMedia("(max-width: 639px), (prefers-reduced-motion: reduce)").matches) return;
    const g = cv.getContext("2d");
    if (!g) return;
    const dots = Array.from({ length: 36 }, (_, i) => ({ x: ((i * 37) % 100) / 100, y: ((i * 61) % 100) / 100, r: 1 + (i % 3), s: 0.00002 + (i % 5) * 0.000008 }));
    let raf = 0;
    const draw = (t: number) => {
      const w = (cv.width = cv.clientWidth), h = (cv.height = cv.clientHeight);
      g.fillStyle = getComputedStyle(cv).getPropertyValue("--ink-3") || "#888";
      g.globalAlpha = 0.35;
      for (const d of dots) { g.beginPath(); g.arc(w * d.x, h * ((d.y + t * d.s) % 1), d.r, 0, 6.283); g.fill(); }
      raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, []);
  return <canvas ref={ref} aria-hidden className="soft-dots" />;
}
