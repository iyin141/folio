import type { ReactNode } from "react";
import "./sections.css";

// Section blocks in the Watermelon UI style (hero, numbered feature grid, FAQ, link list), written by hand
// and restyled with the Control Room tokens. Marketing-style blocks: used on About only, never on data screens.

export function SectionHero({ eyebrow, title, lede, children }: { eyebrow?: string; title: string; lede: ReactNode; children?: ReactNode }) {
  return (
    <header className="sec sec-hero">
      {eyebrow && <span className="label-mono">{eyebrow}</span>}
      <h1>{title}</h1>
      <p>{lede}</p>
      {children}
    </header>
  );
}

export function Section({ id, title, intro, children }: { id: string; title: string; intro?: ReactNode; children: ReactNode }) {
  return (
    <section className="sec" aria-labelledby={`${id}-h`}>
      <div className="sec-head">
        <h2 id={`${id}-h`}>{title}</h2>
        {intro && <p>{intro}</p>}
      </div>
      {children}
    </section>
  );
}

export function FeatureGrid({ items }: { items: { title: string; text: ReactNode }[] }) {
  return (
    <ol className="sec-features">
      {items.map((it, i) => (
        <li key={it.title}>
          <span className="sec-num" aria-hidden>{String(i + 1).padStart(2, "0")}</span>
          <h3>{it.title}</h3>
          <p>{it.text}</p>
        </li>
      ))}
    </ol>
  );
}

export function Faq({ items }: { items: { q: string; a: ReactNode }[] }) {
  return (
    <div className="sec-faq">
      {items.map((it) => (
        <details key={it.q}>
          <summary>{it.q}</summary>
          <div className="prose">{it.a}</div>
        </details>
      ))}
    </div>
  );
}

export function LinkList({ items }: { items: ReactNode[] }) {
  return <ul className="sec-links">{items.map((it, i) => <li key={i}>{it}</li>)}</ul>;
}
