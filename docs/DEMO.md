# Folio: how it works, end to end

Folio answers questions about a library of 762 public-domain books and shows its working. This page is a guided tour; every link below was tried on the VM.

## 0. Open it

Neither app is public. From your PC, open an SSH tunnel to the VM (it stays open while the command runs):

```bash
ssh -p 2020 -N -i ~/.ssh/oracle_f1.key -L 18180:127.0.0.1:8180 -L 18280:127.0.0.1:8280 ubuntu@140.245.40.75
```

Then Folio is at http://127.0.0.1:18180 and PaperLens at http://127.0.0.1:18280. (Use port 22 instead of 2020 if your network allows it.)

## There are no accounts

A visitor is an anonymous browser session: a cookie (`folio_sid`) that expires after 7 days. What a visitor uploads is private to that session; other visitors get a 404 for it, never a hint that it exists. Each session may ask 20 questions and make 5 uploads per day, and the whole site has a daily cap, so a public demo cannot run up a bill. Link uploads are off while the VM's Firecrawl is broken; file uploads work.

## 1. Ask a question and watch the trace

Open this link; the question runs on page load (it takes 20 to 40 seconds on the VM):

- http://127.0.0.1:18180/?q=How%20does%20Jonathan%20Harker%20realise%20he%20is%20a%20prisoner%3F&book=345

You will see, in order: **book routing** (which book), **retrieval** (ten passages with BM25, dense, fused and re-rank scores), then the **streamed answer** with a numbered source. Click **Open in Reader** under a passage to see it highlighted in the book.

Another to try: http://127.0.0.1:18180/?q=What%20profession%20does%20Philip%20Carey%20study%20first%20in%20Paris%3F&book=351 (answer: painting).

## 2. The Reader

http://127.0.0.1:18180/books/345?start=61681&end=63412 opens *Dracula* at the passage the answer cited, highlighted in orange, with the chapter list on the left.

## 3. The library map and the leaderboard

- http://127.0.0.1:18180/galaxy: every book as a point, placed by its embedding and coloured by subject; use 2D/3D and the search box.
- http://127.0.0.1:18180/eval: the benchmark table (BM25, dense, hybrid, two-stage, oracle, no-synopsis) with latency and failure explorer. Click a row to highlight it in the charts.

## 4. Upload your own text (two test visitors)

The script `scripts/demo.py` plays two visitors against a running stack and prints each step. Run it on any machine that can reach the app (here, through the tunnel):

```bash
python scripts/demo.py http://127.0.0.1:18180
```

It uses one upload and two answers of the visitor's daily allowance. Real output from the VM:

```
== Step 1: Two visitors arrive. Each gets its own anonymous session (a cookie), not an account.
  visitor A: GET /api/session -> 200; answers left today: 20, uploads: 0
  visitor B: GET /api/session -> 200; answers left today: 20, uploads: 0

== Step 2: Visitor A uploads a short story (a .txt file). It becomes a private 'book' for A only.
  POST /api/uploads -> 202, status 'queued' (a background job will read and index it)

== Step 3: A background job reads the file, splits it into passages, embeds them and indexes them. We poll its status.
  status: queued
  status: indexing
  status: ready
  ready: 'merrow-island', book id 1000000000

== Step 4: A asks a question only the upload can answer, searching 'my uploads' only (scope 'mine').
  Q: What colour is the door of Anselm Pike's workshop?
  A: Forest green. E1 says the workshop's door "was painted forest green."
  answer type: answer; evidence passages cited: 1

== Step 5: Visitor B (a different session) cannot see A's upload.
  B: GET /api/uploads -> 200, 0 uploads
  B: GET A's upload by id -> 404 (404, not 403: the server does not even confirm it exists)
  B asks the same question in 'my uploads': type 'not_found', answer: No relevant passages were found.

== Step 6: A deletes the upload; its file, passages and vectors are removed.
  DELETE /api/uploads/1049d96f... -> 204
  A: GET /api/uploads -> 0 uploads left
```

In the browser the same flow is: **My uploads** in the sidebar, drop a `.txt`, `.epub`, `.pdf` or `.docx` file, wait for the status to reach *ready*, then on **Ask** choose **My uploads** and ask about it.

## What happens behind the scenes

1. `POST /api/uploads` stores the file and queues a Celery job (queue `uploads`).
2. The worker extracts the text, cuts it into chapters and passages, embeds the passages through the OpenAI embeddings API (once) plus a local BM25 vector, and writes them to Qdrant tagged with the visitor's owner key.
3. `POST /api/ask` runs book routing, hybrid search and a MiniLM re-rank over the visitor's scope, and a Claude Haiku reader writes the answer with citations.
4. An hourly job deletes expired uploads, their passages and their vectors.
