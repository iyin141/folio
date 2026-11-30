# B3a reader: Phase 1

Status: complete. Branch `folio/reader`.

## Commits
- Reader: Claude headless runner, ClaudeReader, Ollama reader, ask graph, /ask SSE, MCP tools
- Progress file + NEEDS.md (this commit)

## Files touched
- `folio/reader/claude_headless/` (errors, runner incl. FakeRunner and incremental JSON streamer, LangChain adapter)
- `folio/reader/` (`prompt.py`, `claude_reader.py`, `ollama_reader.py`, `graph.py`, `__init__.py` registers "claude" and "ollama" in B2's reader registry, `NEEDS.md`)
- `folio/api/routers/ask.py`, `folio/mcp_server/` (`server.py`), `tests/reader/`

## Tests
`.venv/Scripts/python -m pytest`: 68 passed (baseline tests included; 38 new in tests/reader). No network, no claude calls.

## Design notes
- Runner flags per ORCHESTRATION.md, verified against `claude --help` 2.1.305 plus live calls; real claude.exe resolved next to the npm shim; empty temp cwd; never `--bare`.
- Errors: rate limit (backoff 2s, 4s, 2 retries), auth expired (never retried), bad JSON (once), timeout (once). Stream: retried only before the first token.
- Streaming with `--json-schema`: the model answers via a StructuredOutput tool call, so deltas are `input_json_delta.partial_json`. `JsonFieldStreamer` decodes the growing `answer` string from them (schema lists `answer` first); the final `result` line carries `structured_output`, `total_cost_usd`, `usage`. One call gives both live tokens and the structured Answer.
- `tokens_in` = input + cache creation + cache reads (about 5.4k per call, mostly the CLI's own system prompt); `cost_usd_equiv` = `total_cost_usd`.
- Ask graph: `retrieve -> build_evidence -> answer`, events via LangGraph custom stream writer. Default method `two-stage`, resolved through `folio.eval.registry.get_method`; budget from the request. No hits = not_found without a Claude call. Citations event carries only the cited evidence.
- `/ask`: `ask.get_retriever` returns 503 until the integration sets `folio.api.routers.ask.RETRIEVER_FACTORY`; `get_reader` = cached `ClaudeReader`. Both are FastAPI dependencies.
- MCP: `LibraryTools(retriever, passage_lookup)` plain functions + `build_server()` (FastMCP). Passage lookup signature `(book_id, start_char, end_char) -> str`.
- Claude API reader: not built (no API key in this project).

## Live smoke (3 of 5 live calls used)
| call | what | latency | cost (CLI total_cost_usd) | tokens in/out |
|---|---|---|---|---|
| 1 | raw `stream-json` + schema, haiku-5-5, effort low, tiny prompt | 7.4 s wall | 0.001225 | 5186 / 119 |
| 2 | `ClaudeReader.answer` json-schema, 3 passages | 6.8 s | 0.001301 | 5395 / 169 |
| 3 | `ClaudeReader.stream`, 3 passages | 5.9 s total, first token 4.4 s, 8 deltas | 0.000737 | 5397 / 202 |

Output shape (call 2): `{"answer":"The ship Marguerite had sailed for Lisbon.","type":"answer","evidence_ids":["E2"],"confidence":0.98,"choice":null,...}`. Sum of calls 2+3: $0.00204.

## DEFERRED-VM
- Real-retriever `/ask` end to end and `claude` login inside the container (CLI pinned via npm, `~/.claude` mounted, `CLAUDE_CONFIG_DIR`): check `claude -p` works as the container user on arm64.
- Reader eval runs: `FOLIO_READER_MODEL=claude-haiku-5-5`, registry name `claude`.
- Ollama ablation: compose profile + `OLLAMA_URL`, `OLLAMA_MODEL`.

## Open questions
- Effort: default is the CLI default (env `FOLIO_READER_EFFORT`, empty). Smoke used `low`.

## Needs from orchestrator
- Add deps from `folio/reader/NEEDS.md` to pyproject.toml.
- Integration: set `folio.api.routers.ask.RETRIEVER_FACTORY` to B1/B3b's retriever, and give `folio.mcp_server.build_server` the real retriever and B1's passage lookup.
- `docs/progress/` dir existed; nothing else needed from contracts.
