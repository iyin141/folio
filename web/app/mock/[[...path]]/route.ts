// Mock Folio API, served at /mock/* and used when NEXT_PUBLIC_MOCK=1. Mirrors the FastAPI routes and /ask SSE.
import { NextRequest, NextResponse } from "next/server";
import { bookDetail, bookText, buildAsk, galaxy, leaderboard, REAL_BOOKS, runDetail, runList } from "@/lib/mock/data";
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
  if (p[0] === "health") return NextResponse.json({ status: "ok", mock: true });
  if (p[0] === "books" && p.length === 1) {
    const offset = num("offset", 0), limit = num("limit", 50);
    return NextResponse.json({ items: REAL_BOOKS.slice(offset, offset + limit), total: REAL_BOOKS.length, offset, limit });
  }
  if (p[0] === "books" && p.length === 2) return NextResponse.json(bookDetail(Number(p[1])));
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
  if (p[0] === "galaxy") return NextResponse.json(galaxy());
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
  if (p[0] !== "ask") return err(404, "mock route not found");
  const body = (await req.json()) as AskRequest;
  if (!body.question?.trim()) return err(422, "question required");
  const slow = Number(req.headers.get("x-mock-delay") ?? 1);   // tests may pass 0 to skip delays
  const a = buildAsk(body.question, body.book_id, body.method, body.budget);
  const enc = new TextEncoder();
  const stream = new ReadableStream({
    async start(ctl) {
      const send = (ev: AskEvent) => ctl.enqueue(enc.encode(`event: ${ev.event}\ndata: ${JSON.stringify(ev)}\n\n`));
      send({ event: "routing", books: a.routing.books, chosen: a.routing.chosen });
      await sleep(900 * slow);
      send({ event: "retrieval", hits: a.retrieval });
      await sleep(900 * slow);
      if (a.reranked.length) { send({ event: "rerank", hits: a.reranked }); await sleep(700 * slow); }
      for (const t of a.answerText.match(/\S+\s*/g) ?? []) { send({ event: "token", text: t }); await sleep(35 * slow); }
      send({ event: "citations", answer: a.answer, evidence: a.evidence });
      ctl.close();
    },
  });
  return new Response(stream, { headers: { "Content-Type": "text/event-stream", "Cache-Control": "no-cache", "X-Accel-Buffering": "no" } });
}
