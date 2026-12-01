"use client";
import { ThinkingOrb } from "thinking-orbs";
import { useEffect, useState } from "react";

export type OrbPhase = "routing" | "retrieval" | "rerank" | "composing" | "idle";
/** thinking-orbs state names: searching = routing, connecting = retrieving, solving = reranking, composing = answer. */
export type OrbState = "searching" | "connecting" | "solving" | "composing" | "breathing";
const STATE = { routing: "searching", retrieval: "connecting", rerank: "solving", composing: "composing", idle: "breathing" } as const;
const PHASE: Record<OrbState, OrbPhase> = { searching: "routing", connecting: "retrieval", solving: "rerank", composing: "composing", breathing: "idle" };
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

/** Thinking-orb with a one-line status. Pass `state` (orb names) or `phase` (pipeline names). `done` shows a still tick; the orb is paused under reduced motion. */
export default function OrbStatus({ phase, state, done, message }: { phase?: OrbPhase; state?: OrbState; done?: boolean; message?: string }) {
  const reduced = useReducedMotion();
  const p: OrbPhase = state ? PHASE[state] : (phase ?? "idle");
  return (
    <div className="orb-status" data-orb={done ? "done" : p} data-state={done ? "done" : STATE[p]}>
      <span className="orb-dot">
        {done ? <span aria-hidden>&#10003;</span> : <ThinkingOrb state={STATE[p]} size={20} paused={reduced} theme="auto" aria-label={MESSAGE[p]} />}
      </span>
      <span>{done ? (message ?? "Done") : (message ?? MESSAGE[p])}</span>
    </div>
  );
}
