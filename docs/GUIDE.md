# Folio: user guide (beta)

Folio answers questions about books in its library. It shows which passages it used, so you can check the answer
yourself. This is a beta: the library is small, and the scores and pages may change.

Open it at **http://localhost:8180** (local Docker) or the VM address.

## The pages

| Page | What it does | What you need |
|---|---|---|
| **Ask** (`/`) | Type a question, pick one book or the whole library, choose where to search (Library, My uploads or Both), press Ask. The answer streams in. Each `[E1]` chip is one passage the answer used; click it to open the passage in the side sheet. The trace below the answer shows how retrieval found the passages and how long it took. | Indexed books, and a Claude login for the reader (see below) |
| **My uploads** (`/uploads`) | Drop a file (`.txt`, `.epub`, `.pdf`, `.docx`) or paste a link. It is read and indexed, then you can open it or ask about it (it shows on Books and in the Ask picker as "yours"). Only this browser sees your uploads, and they are deleted after a few days. A daily answer limit applies per browser; when it is reached, Ask still shows the passages. | The upload service; links also need Firecrawl |
| **Books** (`/books`) | Every indexed book with its author, size and chunk count. Click one to open the reader. | Indexed books |
| **Reader** (`/books/<id>`) | The book's chapters and text. Cited passages are highlighted. | Indexed books |
| **Galaxy** (`/galaxy`) | A map of the library: each dot is a book, and books with similar subjects sit near each other. | `galaxy.json`, built on the VM (VM_RUNBOOK step "galaxy"). Empty until then. |
| **Leaderboard** (`/eval`) | Benchmark results for each retrieval method (NarrativeQA, QuALITY): accuracy, recall and latency. | An eval run (`make eval`). Empty until one finishes. |
| **About** (`/about`) | What Folio is, the data licences, and how it works. | Nothing |

The sidebar foot has the light/dark toggle. On a phone the sidebar becomes a scrolling bar at the top.

### Questions to try (with the sample books)

- "Why does Elizabeth first refuse Mr Darcy?" (Pride and Prejudice)
- "What does the creature ask Victor Frankenstein to make for him?" (Frankenstein)
- "How does Jonathan Harker realise he is a prisoner?" (Dracula)
- "What is in the bottle labelled DRINK ME?" (Alice's Adventures in Wonderland)
- Whole library: "Which books are set partly at sea?"

## Loading books

Books come from Project Gutenberg's plain-text files. www.gutenberg.org refuses scripted clients (503), so Folio
fetches from the official `gutenberg.pglaf.org` mirror, through the local **Firecrawl**.

Firecrawl is the self-hosted scraper the video pipeline already uses (`http://localhost:3002`, v2 API). Folio sends
`POST /v2/scrape` with `formats: ["rawHtml"]`; for a `text/plain` file that returns the text unchanged. It is used
whenever `--firecrawl-url` or `FIRECRAWL_BASE_URL` is set. Without either, Folio downloads straight from the mirror
with ranged, resumable requests.

1. Check Firecrawl is up: `docker compose ls` should list `firecrawl` as running. If not, run
   `docker compose -f C:/Users/iyino/Videos/fire-crawl/firecrawl/docker-compose.yaml up -d`.
2. Put the embedding models in the data volume (once):

   ```bash
   docker compose exec worker python -m folio.ingest.hf_fetch /app/data/models/fastembed qdrant/bge-small-en-v1.5-onnx-q Qdrant/bm25
   ```

   Write `qdrant/bge-small...` in lower case. fastembed looks for that exact folder name, and Linux paths are
   case-sensitive.
3. List Gutenberg ids, one per line, in `data/sample_books.txt`. The id is the number in the book's Gutenberg URL.
4. Run the ingest:

   ```bash
   # From Git Bash, first: export MSYS_NO_PATHCONV=1   (otherwise /app/... paths are rewritten)
   docker compose run --rm -v ./data:/hostdata -e HF_HUB_OFFLINE=1 worker \
     python -m folio.ingest.cli --no-catalog --n 0 --required-ids /hostdata/sample_books.txt \
       --root /app/data/ingest --qdrant-url http://qdrant:6333 \
       --model-cache /app/data/models/fastembed --offline \
       --firecrawl-url http://host.docker.internal:3002
   ```

   The last line prints `{"indexed": N, "unchanged": N, "missing": N, "failed": N}`. A rerun skips books that are
   already fetched and unchanged, so it is safe after a failure.

5. Rebuild the book-routing index (whole-library questions pick books from it):

   ```bash
   docker compose exec -e HF_HUB_OFFLINE=1 worker python -m folio.retrieval.routing /app/data/ingest --qdrant-url http://qdrant:6333
   ```

   Without it, routing falls back to passage votes and shows "Book 1342" in place of the title.
6. Reload `/books`.

`--no-catalog` skips the 15 MB catalog: titles and authors are read from each book's header. For the full
500-book library, follow `docs/VM_RUNBOOK.md` (catalog, download ranking, GPU embedding).

The sample set is `data/sample_books.txt`: Pride and Prejudice, Frankenstein, Alice in Wonderland, Sherlock
Holmes, Moby Dick, A Tale of Two Cities, Dracula, The Picture of Dorian Gray, Huckleberry Finn, The Metamorphosis,
Jekyll and Hyde, Jane Eyre, A Modest Proposal, The Great Gatsby.

## The reader needs a Claude login

Answers are written by the `claude` CLI on your subscription (no API key). The API and the worker both run from the worker image and mount
`CLAUDE_HOST_DIR` (in `.env`) as its Claude config folder:

- this PC: `CLAUDE_HOST_DIR=C:/Users/iyino/.claude`
- the VM: `CLAUDE_HOST_DIR=/home/ubuntu/.claude`

If the folder does not hold a login, retrieval still works (`/search`), but Ask returns an error that says the
login is missing.

## API

All routes sit behind nginx at `/api` (http://localhost:8180/api/...).

| Route | Use |
|---|---|
| `GET /health` | Service status (Postgres, Qdrant, Redis) |
| `GET /books?offset=0&limit=50` | Indexed books |
| `GET /books/{id}` | One book with its chapters |
| `GET /books/{id}/passage?start=&end=` | The text between two character offsets (a hit's `start_char`/`end_char`) |
| `GET /books/{id}/citations?start=&end=` | Citations and the text around them for that span |
| `GET /search?q=...&book_id=...` | Retrieval only, no reader: ranked passages with scores |
| `POST /ask` | `{"question": "...", "book_id": "..."}`; streams server-sent events (trace, tokens, final answer) |
| `GET /galaxy` | Points for the Galaxy page |
| `GET /eval/runs`, `/eval/runs/{id}`, `/eval/leaderboard` | Benchmark results |
| `GET /metrics` | Prometheus metrics |

Examples:

```bash
curl -s localhost:8180/api/health
curl -s "localhost:8180/api/books?limit=5"
curl -s "localhost:8180/api/search?q=Darcy%20proposal"
curl -sN -X POST localhost:8180/api/ask -H 'Content-Type: application/json' -d '{"question":"Why does Elizabeth refuse Darcy?"}'
```

The full schema is at http://localhost:8180/api/docs.

## When something looks wrong

- **"Failed to fetch" on every page.** The web image was built with the wrong API address. Rebuild it with
  `NEXT_PUBLIC_API_URL=/api`. From Git Bash, run `export MSYS_NO_PATHCONV=1` first (see `web/Dockerfile.prebuilt`).
- **Empty pages.** Nothing is indexed yet (see Loading books). Galaxy and Leaderboard stay empty until their VM steps
  have run.
- **A book "failed" in the ingest.** The log line above it gives the reason. `Could not load model` means the model
  folder is missing or in the wrong case (step 2).
