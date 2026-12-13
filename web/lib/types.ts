// Mirrors folio/contracts.py (and the eval/books router JSON). Keep in sync by hand.
export type Budget = "2k" | "4k" | "8k";

export interface Book {
  id: number;
  gutenberg_id: number | null;
  title: string;
  author: string | null;
  year: number | null;
  subjects: string[];
  n_tokens: number;
  n_chunks: number;
  uploaded: boolean;
}
export interface Chapter { book_id: number; idx: number; title: string | null; start_char: number; end_char: number }
export interface Chunk {
  book_id: number; chapter_idx: number; chunk_idx: number; start_char: number; end_char: number; text: string;
}
export interface Hit {
  chunk: Chunk; score: number;
  bm25: number | null; dense: number | null; fused: number | null; rerank: number | null;
}
export interface BookHit { book: Book; score: number }
export interface Evidence { id: string; chunk: Chunk }
export interface Answer {
  answer: string; type: "answer" | "not_found"; evidence_ids: string[]; confidence: number;
  choice: number | null; tokens_in: number; tokens_out: number; cost_usd_equiv: number;
}

export interface RoutingEvent { event: "routing"; books: BookHit[]; chosen: number[]; ms?: number | null }
export interface RetrievalEvent { event: "retrieval"; hits: Hit[]; ms?: number | null }
export interface RerankEvent { event: "rerank"; hits: Hit[]; ms?: number | null }
export interface TokenEvent { event: "token"; text: string }
export interface CitationsEvent { event: "citations"; answer: Answer; evidence: Evidence[] }
export interface ErrorEvent { event: "error"; message: string; code: string | null }
export type AskEvent = RoutingEvent | RetrievalEvent | RerankEvent | TokenEvent | CitationsEvent | ErrorEvent;

export type AskScope = "all" | "library" | "mine";
export interface AskRequest { question: string; book_id?: number | null; method?: string | null; budget?: Budget | null; scope?: AskScope }

// GET /books
export interface BookList { items: Book[]; total: number; offset: number; limit: number }
// GET /books/{id}
export interface BookDetail {
  book: Book; chapters: Chapter[];
  stats: { n_chapters: number; n_chunks: number; n_tokens: number; sha256: string; status: string };
}
// GET /books/{id}/passage
export interface Passage { book_id: number; start: number; end: number; text: string }
// GET /search
export interface SearchResult { query: string; method: string; k: number; book_id: number | null; routed_books: BookHit[]; hits: Hit[]; timings_ms: Record<string, number> }

// GET /eval/runs, /eval/runs/{id}
export interface Ci { mean: number | null; lo: number; hi: number; n: number }
export interface RunSummary {
  id: string; method: string; dataset: string; budget: string; created_at: string; seed: number;
  limit: number | null; reader: string | null; n_questions: number; n_reader: number;
  config: Record<string, unknown>;
  metrics: Record<string, Partial<Ci> & { p50?: number; p95?: number; cost_usd_equiv?: number | null; tokens_in?: number; tokens_out?: number }>;
}
export type FailureLabel = "wrong book" | "right book, wrong passage" | "reader error";
export interface QResult {
  qid: string; question: string; gold_gutenberg_id: number | null; routing_eligible: boolean;
  routed_gids: (number | null)[]; route_at1: boolean | null; route_at5: boolean | null; recall: boolean | null;
  answer: string | null; choice: number | null; f1: number | null; rouge_l: number | null; meteor: number | null;
  correct: boolean | null; latency_ms: number; tokens_in: number; tokens_out: number; cost_usd_equiv: number;
  evidence_ids: string[]; label: FailureLabel | null;
}
export interface RunDetail extends RunSummary { total: number; offset: number; limit: number; results: QResult[] }

// Leaderboard JSON: folio/eval/leaderboard.py build_leaderboard(). `stages` and `recall_curve` are UI extras
// (see docs/progress/U1-ui.md "Needs from orchestrator"): the backend has no per-stage latency or recall@k curve yet.
export interface LbCell { mean: number; lo?: number; hi?: number; n?: number }
export interface LbRow {
  method: string; cells: Record<string, LbCell | null>; runs: Record<string, string>;
  recall_curve?: Record<string, number>;             // k -> recall proxy
  stages?: Record<string, number[]>;                 // stage -> latency samples (ms)
}
export interface Leaderboard { budget: string; columns: string[]; rows: LbRow[] }

// GET /galaxy: shape shared by folio/retrieval/galaxy_build.py and routers/galaxy.py (s = subject index, b = 0 plain / 1 NarrativeQA / 2 QuALITY)
export interface GalaxyPoint { id: number; x: number; y: number; s: number; b: 0 | 1 | 2; t: string; a: string }
export interface Galaxy { subjects: string[]; points: GalaxyPoint[] }

// Session uploads: GET /session, /uploads, POST /uploads, /uploads/url
export type UploadKind = "file" | "url";
export type UploadStatus = "queued" | "fetching" | "reading" | "indexing" | "ready" | "failed";
export interface Upload {
  id: string; kind: UploadKind; source: string; status: UploadStatus; error: string | null; book_id: number | null;
  title: string | null; author: string | null; bytes: number | null; created_at: string; expires_at: string;
}
export interface UploadLimits {
  max_bytes: number; max_uploads: number; uploads_per_day: number; asks_per_day: number; ttl_days: number;
  accepted: string[]; links_enabled: boolean;
}
export interface SessionInfo { uploads: number; uploads_today: number; asks_left_today: number; limits: UploadLimits }
export interface UrlUploadRequest { url: string }
