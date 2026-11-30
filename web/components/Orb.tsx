"use client";
import { ThinkingOrb } from "thinking-orbs";
import { useEffect, useState } from "react";

export type OrbState = "searching" | "connecting" | "solving" | "composing";
const LABEL: Record<OrbState, string> = { searching: "Routing: searching books", connecting: "Retrieving passages", solving: "Reranking passages", composing: "Writing the answer" };

/** Animated while `state` is set; a quiet tick once the step is `done`; empty before. Frozen under prefers-reduced-motion. */
export default function Orb({ state, done }: { state: OrbState | null; done?: boolean }) {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    const m = matchMedia("(prefers-reduced-motion: reduce)");
    setReduced(m.matches);
    const f = () => setReduced(m.matches);
    m.addEventListener("change", f);
    return () => m.removeEventListener("change", f);
  }, []);
  return (
    <span className="orb" data-orb={state ?? (done ? "done" : "idle")}>
      {state ? (
        <ThinkingOrb state={state} size={64} paused={reduced} aria-label={LABEL[state]} style={{ width: 34, height: 34 }} />
      ) : (
        <span aria-hidden style={{ display: "grid", placeItems: "center", width: 34, height: 34, color: done ? "var(--ok)" : "var(--line-strong)", fontSize: 18 }}>{done ? "✓" : "○"}</span>
      )}
    </span>
  );
}
