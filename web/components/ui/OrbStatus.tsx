"use client";
import { ThinkingOrb } from "thinking-orbs";
import { useEffect, useState } from "react";

export type OrbPhase = "routing" | "retrieval" | "rerank" | "composing" | "idle";
const STATE = { routing: "searching", retrieval: "connecting", rerank: "solving", composing: "composing", idle: "breathing" } as const;
const MESSAGE: Record<OrbPhase, string> = { routing: "Routing: searching books", retrieval: "Retrieving passages", rerank: "Reranking passages", composing: "Writing the answer", idle: "" };

export function useReducedMotion() {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    const m = matchMedia("(prefers-reduced-motion: reduce)");
    setReduced(m.matches);
    const f = () => setReduced(m.matches);
    m.addEventListener("change", f);
    return () => m.removeEventListener("change", f);
  }, []);
  return reduced;
}

/** Thinking-orb with a one-line status. `done` shows a still tick instead; the orb is paused under reduced motion. */
export default function OrbStatus({ phase, done, message }: { phase: OrbPhase; done?: boolean; message?: string }) {
  const reduced = useReducedMotion();
  return (
    <div className="orb-status" data-orb={done ? "done" : phase}>
      <span className="orb-dot">
        {done ? <span aria-hidden>&#10003;</span> : <ThinkingOrb state={STATE[phase]} size={20} paused={reduced} theme="auto" aria-label={MESSAGE[phase]} />}
      </span>
      <span>{done ? (message ?? "Done") : (message ?? MESSAGE[phase])}</span>
    </div>
  );
}
