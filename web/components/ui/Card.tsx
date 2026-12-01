import Link from "next/link";
import type { HTMLAttributes, ReactNode } from "react";

/** Book initials tile (cover stand-in). */
export const initials = (t: string) => t.split(/\s+/).filter((w) => /^[A-Z]/.test(w) && w.length > 2).slice(0, 2).map((w) => w[0]).join("") || t.slice(0, 2).toUpperCase();

/** The one item-card style: same border, radius and fill as Panel. `href` makes the title a link that stretches over the card. */
export default function Card({ title, href, eyebrow, meta, active, children, className = "", ...rest }:
  { title?: ReactNode; href?: string; eyebrow?: ReactNode; meta?: ReactNode; active?: boolean; children?: ReactNode } & Omit<HTMLAttributes<HTMLElement>, "title">) {
  return (
    <article {...rest} className={`card${active ? " chosen" : ""}${href ? " link" : ""}${className ? ` ${className}` : ""}`}>
      {eyebrow && <div className="label-mono">{eyebrow}</div>}
      {title && <h3 className="card-title">{href ? <Link href={href}>{title}</Link> : title}</h3>}
      {meta && <div className="muted card-meta">{meta}</div>}
      {children}
    </article>
  );
}
