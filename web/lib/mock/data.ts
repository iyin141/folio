// Deterministic synthetic corpus for the mock API. All prose is generated placeholder text, not book text.
import type {
  Answer, Book, BookDetail, BookHit, Chapter, Chunk, Evidence, FailureLabel, Galaxy, GalaxyPoint, Hit, Leaderboard,
  LbRow, QResult, RunDetail, RunSummary,
} from "../types";

export function rng(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const gauss = (r: () => number) => Math.sqrt(-2 * Math.log(r() + 1e-9)) * Math.cos(2 * Math.PI * r());

export const SUBJECTS = ["Romance", "Gothic", "Adventure", "Science fiction", "Social satire", "Philosophy", "Mystery", "Children", "War and history", "Poetry and drama", "Travel", "Essays"];

const REAL: [number, string, string, number, number][] = [
  [1342, "Pride and Prejudice", "Austen, Jane", 1813, 0], [158, "Emma", "Austen, Jane", 1815, 0],
  [161, "Sense and Sensibility", "Austen, Jane", 1811, 0], [1260, "Jane Eyre", "Bronte, Charlotte", 1847, 0],
  [768, "Wuthering Heights", "Bronte, Emily", 1847, 1], [84, "Frankenstein", "Shelley, Mary", 1818, 1],
  [345, "Dracula", "Stoker, Bram", 1897, 1], [43, "The Strange Case of Dr. Jekyll and Mr. Hyde", "Stevenson, Robert Louis", 1886, 1],
  [174, "The Picture of Dorian Gray", "Wilde, Oscar", 1890, 1], [2701, "Moby Dick", "Melville, Herman", 1851, 2],
  [120, "Treasure Island", "Stevenson, Robert Louis", 1883, 2], [1184, "The Count of Monte Cristo", "Dumas, Alexandre", 1844, 2],
  [35, "The Time Machine", "Wells, H. G.", 1895, 3], [36, "The War of the Worlds", "Wells, H. G.", 1898, 3],
  [98, "A Tale of Two Cities", "Dickens, Charles", 1859, 4], [1400, "Great Expectations", "Dickens, Charles", 1861, 4],
  [2554, "Crime and Punishment", "Dostoyevsky, Fyodor", 1866, 5], [205, "Walden", "Thoreau, Henry David", 1854, 5],
  [1661, "The Adventures of Sherlock Holmes", "Doyle, Arthur Conan", 1892, 6], [244, "A Study in Scarlet", "Doyle, Arthur Conan", 1887, 6],
  [11, "Alice's Adventures in Wonderland", "Carroll, Lewis", 1865, 7], [16, "Peter Pan", "Barrie, J. M.", 1911, 7],
  [74, "The Adventures of Tom Sawyer", "Twain, Mark", 1876, 7], [76, "Adventures of Huckleberry Finn", "Twain, Mark", 1884, 2],
  [2600, "War and Peace", "Tolstoy, Leo", 1869, 8], [1399, "Anna Karenina", "Tolstoy, Leo", 1877, 0],
  [135, "Les Miserables", "Hugo, Victor", 1862, 8], [1112, "Romeo and Juliet", "Shakespeare, William", 1597, 9],
  [1524, "Hamlet", "Shakespeare, William", 1603, 9], [219, "Heart of Darkness", "Conrad, Joseph", 1899, 10],
];
export const REAL_BOOKS: Book[] = REAL.map(([id, title, author, year, s]) => ({
  id, gutenberg_id: id, title, author, year, subjects: [SUBJECTS[s]], n_tokens: 60000 + (id % 7) * 21000, n_chunks: 90 + (id % 11) * 31, uploaded: false,
}));

const FIRST = ["Margaret", "Edmund", "Clara", "Julian", "Harriet", "Nathaniel", "Lucinda", "Silas", "Theodora", "Ambrose"];
const NOUNS = ["Lantern", "Orchard", "Harbour", "Marsh", "Chapel", "Meridian", "Almanac", "Cartographer", "Inheritance", "Garrison"];
export function bookFor(id: number): Book {
  const real = REAL_BOOKS.find((b) => b.id === id);
  if (real) return real;
  const r = rng(id * 7919);
  return {
    id, gutenberg_id: id, title: `The ${NOUNS[Math.floor(r() * 10)]} of ${FIRST[Math.floor(r() * 10)]} ${NOUNS[Math.floor(r() * 10)]}`,
    author: `${["Ashdown", "Whitlock", "Pemberton", "Larkin", "Vance"][Math.floor(r() * 5)]}, ${FIRST[Math.floor(r() * 10)]}`,
    year: 1800 + Math.floor(r() * 120), subjects: [SUBJECTS[Math.floor(r() * SUBJECTS.length)]], n_tokens: 50000 + Math.floor(r() * 90000), n_chunks: 80 + Math.floor(r() * 200), uploaded: false,
  };
}

const BANK = [
  "The morning came grey and slow over the water, and nobody in the house spoke of what had been said the night before.",
  "She had resolved never to speak of it again, yet the thought returned each time the clock struck the hour.",
  "It was a truth, though an unwelcome one, that the whole matter turned upon a single misunderstanding.",
  "He walked the length of the garden twice before he allowed himself to read the letter a second time.",
  "Pride, in such a case, is a poor counsellor, and prejudice a worse one, for it hides the very thing it fears.",
  "The road ran on between low hedges, and the carriage rocked so that conversation was out of the question.",
  "There is a particular silence that settles on a town when the news is bad and no one wishes to be first to repeat it.",
  "By evening the storm had passed, leaving the lane bright with puddles and the air smelling of cut grass.",
  "They sat a long while without speaking, each waiting for the other to name the thing that lay between them.",
  "I confess that I did not at first understand his meaning, and I was ashamed to ask him to repeat it.",
  "The old servant carried the lamp ahead of them down the passage, and the shadows swung like pendulums on the walls.",
  "Nothing was decided that night, though a great deal was said, and most of it regretted by morning.",
  "She was not in the habit of confessing a fault, but on this occasion she felt it would be dishonest to refuse.",
  "The library smelled of dust and lamp oil, and every book in it seemed to have been read by someone who had since died.",
  "He had expected anger, and was therefore quite unprepared for the quiet and reasonable tone in which she answered.",
];
const CHAPTER_WORDS = ["The Arrival", "A Letter", "The Quarrel", "Winter", "The Journey", "Reckoning", "An Explanation", "The Return"];

const textCache = new Map<number, { text: string; chapters: Chapter[] }>();
export function bookText(id: number) {
  const hit = textCache.get(id);
  if (hit) return hit;
  const r = rng(id * 31 + 5);
  let text = "";
  const chapters: Chapter[] = [];
  const n = 6 + (id % 3);
  for (let c = 0; c < n; c++) {
    const start = text.length;
    text += `CHAPTER ${c + 1}. ${CHAPTER_WORDS[c % CHAPTER_WORDS.length].toUpperCase()}\n\n`;
    for (let p = 0; p < 9; p++) {
      let para = "";
      const ns = 3 + Math.floor(r() * 3);
      for (let s = 0; s < ns; s++) para += BANK[Math.floor(r() * BANK.length)] + " ";
      text += para.trim() + "\n\n";
    }
    chapters.push({ book_id: id, idx: c, title: CHAPTER_WORDS[c % CHAPTER_WORDS.length], start_char: start, end_char: text.length });
  }
  const v = { text, chapters };
  textCache.set(id, v);
  return v;
}

export function bookDetail(id: number): BookDetail {
  const b = bookFor(id);
  const { chapters } = bookText(id);
  return { book: b, chapters, stats: { n_chapters: chapters.length, n_chunks: b.n_chunks, n_tokens: b.n_tokens, sha256: "mock".padEnd(64, "0"), status: "indexed" } };
}

// ---- /ask ----
const ALIAS: Record<number, string> = { 1342: "elizabeth bennet darcy proposal", 2701: "whale ahab ishmael", 345: "vampire count", 84: "monster creature victor" };
const STOP = new Set("the a an of to and in is why what who how does did do for with on at by from his her their it as was were be".split(" "));
export function routeBooks(q: string, only?: number | null, pool: Book[] = REAL_BOOKS): { books: BookHit[]; chosen: number[] } {
  const words = q.toLowerCase().match(/[a-z']+/g)?.filter((w) => !STOP.has(w)) ?? [];
  const scored = pool.map((b) => {
    const hay = `${b.title} ${b.author} ${ALIAS[b.id] ?? ""}`.toLowerCase();
    const lex = words.reduce((s, w) => s + (hay.includes(w) ? 1 : 0), 0);
    const jitter = rng(b.id + q.length * 13)() * 0.35;
    return { book: b, score: +Math.min(0.99, 0.15 + lex * 0.28 + jitter).toFixed(3) };
  });
  const books = (only ? scored.filter((s) => s.book.id === only) : scored).sort((a, b) => b.score - a.score).slice(0, only ? 1 : 6);
  return { books, chosen: books.slice(0, only ? 1 : 3).map((b) => b.book.id) };
}

function chunkAt(bookId: number, k: number): Chunk {
  const { text, chapters } = bookText(bookId);
  const r = rng(bookId * 101 + k * 977);
  let start = Math.floor(r() * (text.length - 900));
  const dot = text.indexOf(". ", start); if (dot > 0 && dot - start < 200) start = dot + 2;   // begin at a sentence
  const end = start + 520 + Math.floor(r() * 300);
  const ch = chapters.find((c) => start >= c.start_char && start < c.end_char) ?? chapters[0];
  return { book_id: bookId, chapter_idx: ch.idx, chunk_idx: Math.floor(start / 800), start_char: start, end_char: end, text: text.slice(start, end) };
}

export function buildAsk(q: string, bookId?: number | null, method?: string | null, budget?: string | null, books: Book[] = REAL_BOOKS) {
  const routing = routeBooks(q, bookId, books);
  const seed = q.length * 17 + (method?.length ?? 0) * 3 + (budget === "8k" ? 5 : budget === "2k" ? 2 : 0);
  const r = rng(seed + 3);
  const n = budget === "8k" ? 8 : budget === "2k" ? 4 : 6;
  const noRerank = method === "bm25" || method === "dense" || method === "hybrid";
  const pool: Hit[] = [];
  for (let i = 0; i < n; i++) {
    const bk = routing.chosen[i % routing.chosen.length];
    const chunk = chunkAt(bk, i + seed);
    const bm25 = 6 + r() * 14, dense = 0.45 + r() * 0.4;
    const fused = (1 / (60 + 1 + Math.floor(r() * 12))) * (1 + dense);
    pool.push({ chunk, score: fused, bm25: method === "dense" ? null : +bm25.toFixed(2), dense: method === "bm25" ? null : +dense.toFixed(3), fused: +fused.toFixed(4), rerank: null });
  }
  const retrieval = [...pool].sort((a, b) => (b.fused ?? 0) - (a.fused ?? 0));
  const reranked: Hit[] = noRerank
    ? []
    : retrieval.map((h) => ({ ...h, rerank: +(r() * 8 - 2).toFixed(2) })).sort((a, b) => (b.rerank ?? 0) - (a.rerank ?? 0)).map((h) => ({ ...h, score: h.rerank! }));
  const finalHits = reranked.length ? reranked : retrieval;
  const used = finalHits.slice(0, 3);
  const evidence: Evidence[] = used.map((h, i) => ({ id: `E${i + 1}`, chunk: h.chunk }));
  const first = (t: string) => t.replace(/^CHAPTER[^\n]*\n+/, "").split(/(?<=\.)\s/).find((s) => s.length > 30)?.replace(/\.$/, "") ?? t.slice(0, 80);
  const lc = (s: string) => s.charAt(0).toLowerCase() + s.slice(1);
  const answerText =
    `The retrieved passages point to the same turn of events: ${lc(first(used[0].chunk.text))} [E1]. ` +
    `A later scene returns to it, where ${lc(first(used[1].chunk.text))} [E2]. ` +
    `The third passage adds that ${lc(first(used[2].chunk.text))} [E3]. ` +
    `(Mock answer built from synthetic placeholder text.)`;
  // deterministic per-answer cost: grows with the budget and with heavier methods
  const tokens_in = ({ "2k": 1900, "4k": 2840, "8k": 5200 } as Record<string, number>)[budget ?? "4k"] + (noRerank ? 0 : 420);
  const tokens_out = 96;
  const cost_usd_equiv = +(tokens_in * 0.00000055 + tokens_out * 0.0000028).toFixed(4);
  // a question asking for something "not in the library" gets the honest not-found answer, with no citations
  if (/not[- ]in[- ]the[- ]library|unanswerable/i.test(q)) {
    const text = "I could not find this in the library. The retrieved passages do not mention it, so I will not guess.";
    return { routing, retrieval, reranked, answerText: text, evidence: [] as Evidence[],
      answer: { answer: text, type: "not_found", evidence_ids: [], confidence: 0.12, choice: null, tokens_in, tokens_out: 24, cost_usd_equiv } as Answer };
  }
  const answer: Answer = { answer: answerText, type: "answer", evidence_ids: evidence.map((e) => e.id), confidence: 0.82, choice: null, tokens_in, tokens_out, cost_usd_equiv };
  return { routing, retrieval, reranked, answerText, answer, evidence };
}

// ---- eval ----
export const METHOD_NAMES = ["bm25", "dense", "hybrid", "hybrid-rerank", "two-stage", "two-stage-dos", "raptor", "oracle-book"];
const QUALITY: Record<string, number> = { bm25: 0.55, dense: 0.6, hybrid: 0.68, "hybrid-rerank": 0.74, "two-stage": 0.79, "two-stage-dos": 0.83, raptor: 0.76, "oracle-book": 0.9 };
const KS = [1, 3, 5, 10, 20, 50];
const ci = (m: number, n: number) => {
  const h = 1.96 * Math.sqrt((m * (1 - m)) / n);
  return { mean: +m.toFixed(3), lo: +Math.max(0, m - h).toFixed(3), hi: +Math.min(1, m + h).toFixed(3), n };
};

function metricsFor(method: string, budget: string) {
  const q = QUALITY[method] * (budget === "2k" ? 0.93 : budget === "8k" ? 1.04 : 1);
  const clamp = (v: number) => Math.min(0.98, v);
  const m: RunSummary["metrics"] = {
    "route@1": ci(clamp(q * 0.8), 5000), "route@5": ci(clamp(q * 1.15), 5000),
    f1: ci(clamp(q * 0.55), 200), rouge_l: ci(clamp(q * 0.5), 200), meteor: ci(clamp(q * 0.52), 200), accuracy: ci(clamp(q * 0.8), 200),
    latency_ms: { p50: Math.round(900 + (1 - q) * 700 + (method.includes("rerank") || method.startsWith("two") ? 600 : 0)), p95: Math.round(2600 + (1 - q) * 2000), n: 200 },
    per_1k: { tokens_in: 3_100_000, tokens_out: 90_000, cost_usd_equiv: +(1.1 + q * 3.2).toFixed(2), n: 200 },
  };
  KS.forEach((k) => (m[`recall_proxy@${k}`] = ci(Math.min(0.99, q * (0.55 + 0.1 * Math.log2(k + 1))), 5000)));
  return m;
}

let runsCache: RunSummary[] | null = null;
export function runList(): RunSummary[] {
  if (runsCache) return runsCache;
  const out: RunSummary[] = [];
  for (const method of METHOD_NAMES) for (const dataset of ["narrativeqa", "quality"]) for (const budget of ["2k", "4k", "8k"]) {
    out.push({
      id: `20261120T100000-${method}-${dataset}-${budget}`, method, dataset, budget, created_at: "2026-11-20T10:00:00+00:00", seed: 0, limit: null,
      reader: budget === "4k" ? "claude-haiku-5-5" : null, n_questions: 5000, n_reader: budget === "4k" ? 200 : 0, config: {}, metrics: metricsFor(method, budget),
    });
  }
  runsCache = out;
  return out;
}

export function runDetail(id: string, offset: number, limit: number, label?: string | null): RunDetail | null {
  const s = runList().find((r) => r.id === id);
  if (!s) return null;
  const r = rng(id.length * 131 + id.charCodeAt(20));
  const failRate = 1 - QUALITY[s.method] * 0.9;
  const all: QResult[] = Array.from({ length: 200 }, (_, i) => {
    const failed = r() < failRate;
    const lab: FailureLabel | null = !failed ? null : (["wrong book", "right book, wrong passage", "reader error"] as const)[Math.floor(r() * 3)];
    const b = REAL_BOOKS[Math.floor(r() * REAL_BOOKS.length)];
    const other = REAL_BOOKS[(REAL_BOOKS.indexOf(b) + 3) % REAL_BOOKS.length];
    const wrongBook = lab === "wrong book";
    return {
      qid: `${s.dataset === "quality" ? "q" : "n"}${1000 + i}`,
      question: `What does the narrator reveal about ${b.title.split(" ").slice(-1)[0]} in the ${["first", "second", "final"][i % 3]} part of the book? (mock ${i})`,
      gold_gutenberg_id: b.gutenberg_id, routing_eligible: true, routed_gids: wrongBook ? [other.gutenberg_id, 98, 11] : [b.gutenberg_id, other.gutenberg_id],
      route_at1: !wrongBook, route_at5: !wrongBook, recall: lab === null || lab === "reader error",
      answer: lab === null ? "A short mock answer." : "An incorrect mock answer.", choice: null,
      f1: lab === null ? +(0.6 + r() * 0.4).toFixed(2) : +(r() * 0.3).toFixed(2), rouge_l: +r().toFixed(2), meteor: +r().toFixed(2), correct: lab === null,
      latency_ms: Math.round(700 + r() * 2500), tokens_in: 2800, tokens_out: 90, cost_usd_equiv: 0.002, evidence_ids: ["E1", "E2", "E3"], label: lab,
    };
  });
  const rows = all.filter((x) => !label || x.label === label);
  return { ...s, total: rows.length, offset, limit, results: rows.slice(offset, offset + limit) };
}

export function leaderboard(budget = "4k"): Leaderboard {
  const runs = runList().filter((r) => r.budget === budget);
  const columns = ["Book routing @1", "Book routing @5", "Passage recall proxy @10", "NarrativeQA F1", "NarrativeQA ROUGE-L", "NarrativeQA METEOR (exact)", "QuALITY acc.", "p50 latency (ms)", "$ per 1k questions (equiv.)"];
  const rows: LbRow[] = METHOD_NAMES.map((method) => {
    const nq = runs.find((r) => r.method === method && r.dataset === "narrativeqa")!;
    const ql = runs.find((r) => r.method === method && r.dataset === "quality")!;
    const c = (r: RunSummary, k: string) => { const m = r.metrics[k]; return { mean: m.mean!, lo: m.lo, hi: m.hi, n: m.n }; };
    const rr = rng(method.length * 77 + method.charCodeAt(0));
    const heavy = method.includes("rerank") || method.startsWith("two") || method === "raptor";
    const stage = (base: number, spread: number) => Array.from({ length: 120 }, () => Math.round(base * (0.6 + rr() * spread + rr() * rr())));
    return {
      method,
      cells: {
        "Book routing @1": c(nq, "route@1"), "Book routing @5": c(nq, "route@5"), "Passage recall proxy @10": c(nq, "recall_proxy@10"),
        "NarrativeQA F1": c(nq, "f1"), "NarrativeQA ROUGE-L": c(nq, "rouge_l"), "NarrativeQA METEOR (exact)": c(nq, "meteor"), "QuALITY acc.": c(ql, "accuracy"),
        "p50 latency (ms)": { mean: nq.metrics.latency_ms.p50! }, "$ per 1k questions (equiv.)": { mean: nq.metrics.per_1k.cost_usd_equiv! },
      },
      runs: { narrativeqa: nq.id, quality: ql.id },
      recall_curve: Object.fromEntries(KS.map((k) => [String(k), nq.metrics[`recall_proxy@${k}`].mean!])),
      stages: { routing: stage(60, 0.6), retrieval: stage(120, 0.8), rerank: heavy ? stage(380, 0.7) : stage(2, 0.3), reader: stage(1400, 0.9) },
    };
  });
  return { budget, columns, rows };
}

// ---- galaxy ----
const galaxyCache = new Map<number, Galaxy>();   // keyed by size: the route takes ?n= or a mock-galaxy-n cookie
export function galaxy(n = 5000): Galaxy {
  const hit = galaxyCache.get(n);
  if (hit) return hit;
  const r = rng(42);
  const centres = SUBJECTS.map((_, i) => [Math.cos((i / SUBJECTS.length) * 6.283) * 7 + gauss(r) * 0.8, Math.sin((i / SUBJECTS.length) * 6.283) * 7 + gauss(r) * 0.8]);
  const points: GalaxyPoint[] = [];
  for (let i = 0; i < n; i++) {
    const real = i < REAL_BOOKS.length ? REAL_BOOKS[i] : null;
    const id = real ? real.id : 100000 + i;
    const b = real ?? bookFor(id);
    const s = real ? SUBJECTS.indexOf(real.subjects[0]) : Math.floor(r() * SUBJECTS.length);
    const bench = (real ? (i % 2 ? 1 : 2) : r() < 0.07 ? (r() < 0.7 ? 1 : 2) : 0) as 0 | 1 | 2;
    points.push({ id, x: +(centres[s][0] + gauss(r) * 1.6).toFixed(3), y: +(centres[s][1] + gauss(r) * 1.6).toFixed(3), s, b: bench, t: b.title, a: b.author ?? "" });
  }
  const g = { subjects: SUBJECTS, points };
  galaxyCache.set(n, g);
  return g;
}
