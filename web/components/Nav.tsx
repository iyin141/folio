"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { MOCK } from "@/lib/api";

const LINKS = [["/", "Ask"], ["/galaxy", "Galaxy"], ["/eval", "Leaderboard"], ["/about", "About"]] as const;

export default function Nav() {
  const path = usePathname();
  const [theme, setTheme] = useState<string>("light");
  useEffect(() => setTheme(document.documentElement.dataset.theme ?? "light"), []);
  const flip = () => {
    const t = theme === "dark" ? "light" : "dark";
    setTheme(t);
    document.documentElement.dataset.theme = t;
    try { localStorage.setItem("folio-theme", t); } catch {}
  };
  return (
    <header className="topbar">
      <div className="topbar-in">
        <Link href="/" className="brand">Fol<span>io</span></Link>
        <nav className="nav" aria-label="Main">
          {LINKS.map(([href, label]) => (
            <Link key={href} href={href} aria-current={(href === "/" ? path === "/" || path.startsWith("/books") : path.startsWith(href)) ? "page" : undefined}>{label}</Link>
          ))}
        </nav>
        {MOCK && <span className="tag" title="Served by the built-in mock API">mock data</span>}
        <button className="btn" onClick={flip} aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}>{theme === "dark" ? "Light" : "Dark"}</button>
      </div>
    </header>
  );
}
