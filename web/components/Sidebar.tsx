"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { MOCK } from "@/lib/api";
import ThemeToggle from "./ThemeToggle";

const I = ({ children }: { children: ReactNode }) => (
  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>{children}</svg>
);
const ICON = {
  ask: <I><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" /></I>,
  galaxy: <I><circle cx="12" cy="12" r="2" /><circle cx="5" cy="7" r="1" /><circle cx="19" cy="9" r="1" /><circle cx="16" cy="19" r="1" /><circle cx="6" cy="17" r="1" /></I>,
  books: <I><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20V3H6.5A2.5 2.5 0 0 0 4 5.5z" /><path d="M20 17v4H6.5A2.5 2.5 0 0 1 4 18.5" /></I>,
  uploads: <I><path d="M12 16V4M7 9l5-5 5 5M4 20h16" /></I>,
  board: <I><path d="M5 21V10M12 21V3M19 21v-7" /></I>,
  about: <I><circle cx="12" cy="12" r="9" /><path d="M12 8h.01M11 12h1v4h1" /></I>,
};
type Item = { href: string; label: string; icon: ReactNode; on: (p: string) => boolean };
const GROUPS: { title: string; items: Item[] }[] = [
  { title: "Library", items: [
    { href: "/", label: "Ask", icon: ICON.ask, on: (p) => p === "/" },
    { href: "/galaxy", label: "Galaxy", icon: ICON.galaxy, on: (p) => p.startsWith("/galaxy") },
    { href: "/books", label: "Books", icon: ICON.books, on: (p) => p.startsWith("/books") },
    { href: "/uploads", label: "My uploads", icon: ICON.uploads, on: (p) => p.startsWith("/uploads") },
  ] },
  { title: "Benchmark", items: [{ href: "/eval", label: "Leaderboard", icon: ICON.board, on: (p) => p.startsWith("/eval") }] },
  { title: "About", items: [{ href: "/about", label: "About", icon: ICON.about, on: (p) => p.startsWith("/about") }] },
];

export default function Sidebar() {
  const path = usePathname();
  const link = (i: Item, icon: boolean) => (
    <Link key={i.href} href={i.href} className="nav-link" aria-current={i.on(path) ? "page" : undefined}>{icon && i.icon}{i.label}</Link>
  );
  return (
    <>
      <div className="mobile-bar">
        <Link href="/" className="brand-sm">Folio</Link>
        <nav aria-label="Main">{GROUPS.flatMap((g) => g.items).map((i) => link(i, false))}</nav>
        <ThemeToggle />
      </div>
      <aside className="sidebar">
        <Link href="/" className="brand"><b>Folio</b><span className="label-mono">ask a library</span></Link>
        <nav aria-label="Main">
          {GROUPS.map((g) => (
            <div key={g.title}>
              <div className="group label-mono">{g.title}</div>
              {g.items.map((i) => link(i, true))}
            </div>
          ))}
        </nav>
        <div className="foot">
          <ThemeToggle />
          {MOCK && <span className="badge" title="Served by the built-in mock API">mock data</span>}
        </div>
      </aside>
    </>
  );
}
