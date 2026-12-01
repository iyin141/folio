import type { AskEvent, AskRequest, BookDetail, BookList, Galaxy, Leaderboard, Passage, RunDetail, RunSummary, SearchResult, SessionInfo, Upload } from "./types";

// NEXT_PUBLIC_MOCK=1 serves the in-app mock at /mock; otherwise NEXT_PUBLIC_API_URL (default /api, the nginx path).
export const MOCK = process.env.NEXT_PUBLIC_MOCK === "1";
export const API_BASE = MOCK ? "/mock" : (process.env.NEXT_PUBLIC_API_URL ?? "/api").replace(/\/$/, "");

async function get<T>(path: string, params?: Record<string, string | number | null | undefined>): Promise<T> {
  const qs = params ? Object.entries(params).filter(([, v]) => v != null && v !== "").map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join("&") : "";
  const res = await fetch(`${API_BASE}${path}${qs ? `?${qs}` : ""}`);
  if (!res.ok) throw new Error(`${res.status} ${(await res.json().catch(() => ({ detail: res.statusText }))).detail ?? res.statusText}`);
  return res.json();
}

async function send<T>(path: string, init: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, init);
  if (!res.ok) throw new Error(`${res.status} ${(await res.json().catch(() => ({ detail: res.statusText }))).detail ?? res.statusText}`);
  return (res.status === 204 ? undefined : await res.json()) as T;
}

export const api = {
  session: () => get<SessionInfo>("/session"),
  uploads: () => get<Upload[]>("/uploads"),
  uploadFile: (file: File) => { const f = new FormData(); f.append("file", file); return send<Upload>("/uploads", { method: "POST", body: f }); },
  uploadUrl: (url: string) => send<Upload>("/uploads/url", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ url }) }),
  deleteUpload: (id: string) => send<void>(`/uploads/${encodeURIComponent(id)}`, { method: "DELETE" }),
  books: (offset = 0, limit = 50) => get<BookList>("/books", { offset, limit }),
  book: (id: number) => get<BookDetail>(`/books/${id}`),
  passage: (id: number, start: number, end: number) => get<Passage>(`/books/${id}/passage`, { start, end }),
  search: (q: string, method = "hybrid", k = 10, book_id?: number) => get<SearchResult>("/search", { q, method, k, book_id }),
  galaxy: () => get<Galaxy>("/galaxy"),
  runs: () => get<RunSummary[]>("/eval/runs"),
  run: (id: string, offset = 0, limit = 50, label?: string | null) => get<RunDetail>(`/eval/runs/${encodeURIComponent(id)}`, { offset, limit, label }),
  leaderboard: (budget = "4k") => get<Leaderboard>("/eval/leaderboard", { budget }),
};

/** POST /ask and yield parsed SSE events (EventSource cannot POST, so read the fetch body stream). */
export async function* askStream(req: AskRequest, signal?: AbortSignal): AsyncGenerator<AskEvent> {
  const res = await fetch(`${API_BASE}/ask`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(req), signal });
  if (!res.ok || !res.body) {
    yield { event: "error", code: null, message: `${res.status} ${(await res.json().catch(() => ({ detail: res.statusText }))).detail ?? res.statusText}` };
    return;
  }
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += value;
    let i: number;
    while ((i = buf.search(/\r?\n\r?\n/)) >= 0) {
      const block = buf.slice(0, i);
      buf = buf.slice(i).replace(/^\r?\n\r?\n/, "");
      const data = block.split(/\r?\n/).filter((l) => l.startsWith("data:")).map((l) => l.slice(5).trimStart()).join("\n");
      if (data) yield JSON.parse(data) as AskEvent;
    }
  }
}
