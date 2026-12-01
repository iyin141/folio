"use client";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

/** Remounts on route change so the CSS fade replays. Off under prefers-reduced-motion (see globals.css). */
export default function RouteFade({ children }: { children: ReactNode }) {
  return <div key={usePathname()} className="route-fade">{children}</div>;
}
