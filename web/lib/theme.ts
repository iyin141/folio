"use client";
import { useEffect, useState } from "react";

export const THEME_KEY = "folio-theme";
export type Theme = "dark" | "light";

const read = (): Theme => (document.documentElement.classList.contains("light") ? "light" : "dark");

/** Current theme, following the class on <html> (set by the toggle and the pre-paint script). */
export function useTheme(): Theme {
  const [t, setT] = useState<Theme>("dark");
  useEffect(() => {
    setT(read());
    const mo = new MutationObserver(() => setT(read()));
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    return () => mo.disconnect();
  }, []);
  return t;
}

export function setTheme(t: Theme) {
  const c = document.documentElement.classList;
  c.remove("dark", "light");
  c.add(t);
  try { localStorage.setItem(THEME_KEY, t); } catch {}
}
