import type { Book, Evidence } from "./types";

// Client-side only: Markdown and BibTeX built from the answer's evidence and the routed books' title/author/year.
export interface Source { n: string; ev: Evidence; book: Book | undefined }

const title = (s: Source) => s.book?.title ?? `Book ${s.ev.chunk.book_id}`;
const esc = (s: string) => s.replace(/[{}\\]/g, " ");   // BibTeX braces and backslashes would break the entry
const slug = (s: string, n: number) => s.toLowerCase().replace(/[^a-z0-9]+/g, "").slice(0, n);

export function markdown(question: string, body: string, sources: Source[]): string {
  const refs = sources.map((s) => `${s.n}. *${title(s)}*${s.book?.author ? `, ${s.book.author}` : ""}, chapter ${s.ev.chunk.chapter_idx + 1} (characters ${s.ev.chunk.start_char}-${s.ev.chunk.end_char})`);
  return `# ${question}\n\n${body}${refs.length ? `\n\n## Sources\n\n${refs.join("\n")}` : ""}\n`;
}

/** One @book entry per cited book and chapter; passages in the same chapter share the entry. */
export function bibtex(sources: Source[]): string {
  const groups = new Map<string, Source[]>();
  for (const s of sources) {
    const k = `${s.ev.chunk.book_id}:${s.ev.chunk.chapter_idx}`;
    groups.set(k, [...(groups.get(k) ?? []), s]);
  }
  return [...groups.values()].map((g) => {
    const s = g[0], ch = s.ev.chunk.chapter_idx + 1;
    const fields = [
      `title = {${esc(title(s))}}`,
      s.book?.author ? `author = {${esc(s.book.author)}}` : "",
      s.book?.year ? `year = {${s.book.year}}` : "",
      `chapter = {${ch}}`,
      `note = {Folio passage${g.length > 1 ? "s" : ""} ${g.map((x) => x.n).join(", ")}}`,
    ].filter(Boolean);
    return `@book{${slug(s.book?.author?.split(/[ ,]+/).pop() ?? "", 12)}${slug(title(s), 8) || "book"}ch${ch},\n  ${fields.join(",\n  ")}\n}`;
  }).join("\n\n") + "\n";
}

export function download(name: string, text: string, type = "text/plain") {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
