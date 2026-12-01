// Mock Folio API, served at /mock/* and used when NEXT_PUBLIC_MOCK=1. Mirrors the FastAPI routes and /ask SSE.
import { NextRequest, NextResponse } from "next/server";
import { bookDetail, bookText, buildAsk, galaxy, leaderboard, REAL_BOOKS, runDetail, runList } from "@/lib/mock/data";
import { addUpload, countAsk, getUpload, listUploads, poolFor, removeUpload, sessionInfo, uploadedBook, uploadedBooks } from "@/lib/mock/uploads";
import type { AskEvent, AskRequest } from "@/lib/types";

export const dynamic = "force-dynamic";
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const err = (status: number, detail: string) => NextResponse.json({ detail }, { status });

export async function GET(req: NextRequest, { params }: { params: Promise<{ path?: string[] }> }) {
  const p = (await params).path ?? [];
  const q = req.nextUrl.searchParams;
  const num = (k: string, d: number) => (q.get(k) !== null ? Number(q.get(k)) : d);

  // a "mock-empty=1" cookie serves an empty corpus, so the empty states can be seen and tested
  const empty = req.cookies.get("mock-empty")?.value === "1";
  if (empty && p[0] === "books" && p.length === 1) return NextResponse.json({ items: [], total: 0, offset: 0, limit: num("limit", 50) });
  if (empty && p[0] === "galaxy") return NextResponse.json({ subjects: [], points: [] });
  if (empty && p[0] === "eval" && p[1] === "leaderboard") return NextResponse.json({ budget: q.get("budget") ?? "4k", columns: [], rows: [] });
  if (empty && p[0] === "eval" && p[1] === "runs" && p.length === 2) return NextResponse.json([]);
  if (p[0] === "session") return NextResponse.json(sessionInfo(req.cookies.get("mock-links-off")?.value === "1"));
  if (p[0] === "uploads" && p.length === 1) return NextResponse.json(listUploads());
  if (p[0] === "uploads" && p.length === 2) { const u = getUpload(p[1]); return u ? NextResponse.json(u) : err(404, "That upload was not found."); }
  if (p[0] === "health") return NextResponse.json({ status: "ok", mock: true });
  if (p[0] === "books" && p.length === 1) {
    const offset = num("offset", 0), limit = num("limit", 50);
    const all = [...uploadedBooks(), ...REAL_BOOKS];
    return NextResponse.json({ items: all.slice(offset, offset + limit), total: all.length, offset, limit });
  }
  if (p[0] === "books" && p.length === 2) {
    const d = bookDetail(Number(p[1])), up = uploadedBook(Number(p[1]));
    if (Number(p[1]) >= 1_000_000_000 && !up) return err(404, "That book was not found.");
    return NextResponse.json(up ? { ...d, book: up } : d);
  }
  if (p[0] === "books" && p[2] === "passage") {
    const id = Number(p[1]), start = num("start", 0), end = num("end", 0);
    const { text } = bookText(id);
    if (!(start >= 0 && end > start && end <= text.length)) return err(422, `need 0 <= start < end <= ${text.length}`);
    if (end - start > 20000) return err(422, "passage longer than 20000 chars");
    return NextResponse.json({ book_id: id, start, end, text: text.slice(start, end) });
  }
  if (p[0] === "search") {
    const query = q.get("q") ?? "";
    if (!query) return err(422, "q required");
    const a = buildAsk(query, q.get("book_id") ? Number(q.get("book_id")) : null, q.get("method"), null);
    return NextResponse.json({ query, method: q.get("method") ?? "hybrid", k: num("k", 10), book_id: null, routed_books: a.routing.books, hits: a.reranked.length ? a.reranked : a.retrieval, timings_ms: { routing: 41, retrieval: 118 } });
  }
  if (p[0] === "galaxy") return NextResponse.json(galaxy(Math.min(20000, Math.max(30, Number(q.get("n") ?? req.cookies.get("mock-galaxy-n")?.value) || 5000))));
  if (p[0] === "eval" && p[1] === "leaderboard") return NextResponse.json(leaderboard(q.get("budget") ?? "4k"));
  if (p[0] === "eval" && p[1] === "runs" && p.length === 2) return NextResponse.json(runList());
  if (p[0] === "eval" && p[1] === "runs" && p.length === 3) {
    const d = runDetail(p[2], num("offset", 0), num("limit", 50), q.get("label"));
    return d ? NextResponse.json(d) : err(404, `no eval run '${p[2]}'`);
  }
  return err(404, "mock route not found");
}

export async function POST(req: NextRequest, { params }: { params: Promise<{ path?: string[] }> }) {
  const p = (await params).path ?? [];
  if (p[0] === "uploads" && p.length === 1) {
    const f = (await req.formData()).get("file");
    if (!(f instanceof File)) return err(400, "No file was sent.");
    return addResult(addUpload("file", f.name, f.size));
  }
  if (p[0] === "uploads" && p[1] === "url") {
    if (req.cookies.get("mock-links-off")?.value === "1") return err(503, "Adding links is switched off on this server.");
    return addResult(addUpload("url", String(((await req.json()) as { url?: string }).url ?? ""), null));
  }
  if (p[0] !== "ask") return err(404, "mock route not found");
  const body = (await req.json()) as AskRequest;
  if (!body.question?.trim()) return err(422, "question required");
  const slow = Number(req.headers.get("x-mock-delay") ?? 1);   // tests may pass 0 to skip delays
  // a question containing "limit" (or a mock-limited=1 cookie) ends like a capped session: retrieval, then rate_limited
  const limited = /limit/i.test(body.question) || req.cookies.get("mock-limited")?.value === "1";
  const pool = poolFor(body.scope);
  if (!limited) countAsk();
  const enc = new TextEncoder();
  const stream = new ReadableStream({
    async start(ctl) {
      const send = (ev: AskEvent) => ctl.enqueue(enc.encode(`event: ${ev.event}\ndata: ${JSON.stringify(ev)}\n\n`));
      const only = body.book_id && pool.some((b) => b.id === body.book_id) ? body.book_id : null;
      if (pool.length === 0 || (body.book_id && !only)) { send({ event: "routing", books: [], chosen: [] }); ctl.close(); return; }
      const a = buildAsk(body.question, only, body.method, body.budget, pool);
      send({ event: "routing", books: a.routing.books, chosen: a.routing.chosen });
      await sleep(900 * slow);
      send({ event: "retrieval", hits: a.retrieval });
      await sleep(900 * slow);
      if (a.reranked.length) { send({ event: "rerank", hits: a.reranked }); await sleep(700 * slow); }
      if (limited) {
        send({ event: "error", code: "rate_limited", message: "Daily answer limit reached for this browser." });
        ctl.close();
        return;
      }
      for (const t of a.answerText.match(/\S+\s*/g) ?? []) { send({ event: "token", text: t }); await sleep(35 * slow); }
      send({ event: "citations", answer: a.answer, evidence: a.evidence });
      ctl.close();
    },
  });
  return new Response(stream, { headers: { "Content-Type": "text/event-stream", "Cache-Control": "no-cache", "X-Accel-Buffering": "no" } });
}

export async function DELETE(_req: NextRequest, { params }: { params: Promise<{ path?: string[] }> }) {
  const p = (await params).path ?? [];
  if (p[0] === "uploads" && p.length === 2) return removeUpload(p[1]) ? new Response(null, { status: 204 }) : err(404, "That upload was not found.");
  return err(404, "mock route not found");
}

function addResult(r: ReturnType<typeof addUpload>) {
  return Array.isArray(r) ? err(r[0], r[1]) : NextResponse.json(r, { status: 202 });
}
