// Regenerates ask_mock_sse.txt from the UI mock: node --experimental-strip-types tests/api/fixtures/gen_ask_mock.mts
import { buildAsk } from "../../../web/lib/mock/data.ts";
for (const method of ["hybrid", "two-stage-dos"]) {
  const a = buildAsk("Who hid the silver compass?", null, method, "4k");
  const evs: any[] = [{ event: "routing", books: a.routing.books, chosen: a.routing.chosen, ms: 42 }, { event: "retrieval", hits: a.retrieval, ms: 180 }];
  if (a.reranked.length) evs.push({ event: "rerank", hits: a.reranked, ms: 610 });
  for (const t of a.answerText.match(/\S+\s*/g) ?? []) evs.push({ event: "token", text: t });
  evs.push({ event: "citations", answer: a.answer, evidence: a.evidence });
  for (const ev of evs) process.stdout.write(`event: ${ev.event}\ndata: ${JSON.stringify(ev)}\n\n`);
  process.stdout.write("#--\n");
}
