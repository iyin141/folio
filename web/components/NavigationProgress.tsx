"use client";
import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";

/** Thin accent bar at the top: starts on an internal link click, finishes when the pathname changes. */
export default function NavigationProgress() {
  const pathname = usePathname();
  const prev = useRef(pathname);
  const timer = useRef<number | null>(null);
  const bar = () => document.getElementById("nav-progress");

  useEffect(() => {
    const onClick = (e: MouseEvent) => {
      const a = (e.target as Element | null)?.closest?.("a[href]") as HTMLAnchorElement | null;
      if (!a || a.target === "_blank" || a.hasAttribute("download") || !(a.getAttribute("href") ?? "").startsWith("/")) return;
      bar()?.classList.remove("nav-progress--done");
      bar()?.classList.add("nav-progress--active");
    };
    document.addEventListener("click", onClick, true);
    return () => document.removeEventListener("click", onClick, true);
  }, []);

  useEffect(() => {
    if (pathname === prev.current) return;
    prev.current = pathname;
    bar()?.classList.remove("nav-progress--active");
    bar()?.classList.add("nav-progress--done");
    if (timer.current) clearTimeout(timer.current);
    timer.current = window.setTimeout(() => bar()?.classList.remove("nav-progress--done"), 400);
  }, [pathname]);

  return <div id="nav-progress" aria-hidden="true" />;
}
