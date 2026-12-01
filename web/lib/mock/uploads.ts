// In-memory session uploads for the mock API (one "browser": the mock has no cookies of its own).
// Each poll (list or get) moves every unfinished upload one status forward, so the UI can be watched going queued -> ready.
import { REAL_BOOKS } from "./data";
import type { Book, SessionInfo, Upload, UploadLimits, UploadStatus } from "../types";

export const UPLOAD_BOOK_ID_BASE = 1_000_000_000;
const MAX_ASKS = 20;
export const LIMITS: UploadLimits = {
  max_bytes: 5 * 1048576, max_uploads: 10, uploads_per_day: 50, asks_per_day: MAX_ASKS, ttl_days: 7,
  accepted: [".txt", ".epub", ".pdf", ".docx"], links_enabled: true,
};

interface State { uploads: Upload[]; next: number; today: number; asks: number }
const g = globalThis as unknown as { __folioMockUploads?: State };
const st = (): State => (g.__folioMockUploads ??= { uploads: [], next: 1, today: 0, asks: 0 });

const FLOW: Record<"file" | "url", UploadStatus[]> = {
  file: ["queued", "reading", "indexing", "ready"], url: ["queued", "fetching", "reading", "indexing", "ready"],
};
const books = new Map<string, Book>();   // upload id -> its book

function advance(u: Upload) {
  if (u.status === "ready" || u.status === "failed") return;
  if (u.status === "reading" && /bad/i.test(u.source)) { u.status = "failed"; u.error = "Not enough text to index. Try a longer document."; return; }
  const flow = FLOW[u.kind];
  u.status = flow[flow.indexOf(u.status) + 1];
  if (u.status === "ready") {
    const id = UPLOAD_BOOK_ID_BASE + st().next++;
    const title = u.kind === "url" ? new URL(u.source).hostname : u.source.replace(/\.[^.]+$/, "");
    u.book_id = id; u.title = title; u.author = null;
    books.set(u.id, { id, gutenberg_id: null, title, author: null, year: null, subjects: [], n_tokens: 42000, n_chunks: 64, uploaded: true });
  }
}

export const listUploads = (): Upload[] => { const s = st(); s.uploads.forEach(advance); return [...s.uploads].reverse(); };
export const getUpload = (id: string): Upload | undefined => { const u = st().uploads.find((x) => x.id === id); if (u) advance(u); return u; };
export const uploadedBooks = (): Book[] => st().uploads.flatMap((u) => (books.has(u.id) ? [books.get(u.id)!] : []));
export const uploadedBook = (id: number) => uploadedBooks().find((b) => b.id === id);
export const poolFor = (scope: string | undefined): Book[] => (scope === "library" ? REAL_BOOKS : scope === "mine" ? uploadedBooks() : [...REAL_BOOKS, ...uploadedBooks()]);

export function sessionInfo(linksOff: boolean): SessionInfo {
  const s = st();
  return { uploads: s.uploads.length, uploads_today: s.today, asks_left_today: MAX_ASKS - s.asks, limits: { ...LIMITS, links_enabled: !linksOff } };
}
export const countAsk = () => { st().asks += 1; };

/** Returns the new upload, or [status, detail] when refused (same sentences as the real API). */
export function addUpload(kind: "file" | "url", source: string, bytes: number | null): Upload | [number, string] {
  const s = st();
  if (kind === "file") {
    if (!LIMITS.accepted.some((e) => source.toLowerCase().endsWith(e))) return [400, `That file type is not supported. Use ${LIMITS.accepted.join(", ")}.`];
    if ((bytes ?? 0) > LIMITS.max_bytes) return [413, "That file is too large. Choose a smaller one."];
  } else if (!/^https?:\/\/[^/\s]+\.[^/\s]+/i.test(source)) return [400, "That link is not valid. Use a full http or https address."];
  if (s.uploads.length >= LIMITS.max_uploads) return [429, "You have reached the limit of live uploads. Delete one, then try again."];
  if (s.today >= LIMITS.uploads_per_day) return [429, "You have reached today's upload limit. Try again tomorrow."];
  s.today += 1;
  const now = Date.now();
  const u: Upload = {
    id: `${now.toString(16)}${s.today.toString(16)}`.padStart(32, "0"), kind, source, status: "queued", error: null, book_id: null, title: null, author: null, bytes,
    created_at: new Date(now).toISOString(), expires_at: new Date(now + LIMITS.ttl_days * 86_400_000).toISOString(),
  };
  s.uploads.push(u);
  return u;
}

export function removeUpload(id: string): boolean {
  const s = st(), n = s.uploads.length;
  s.uploads = s.uploads.filter((u) => u.id !== id);
  books.delete(id);
  return s.uploads.length < n;
}
