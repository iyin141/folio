"""Book synopses for the `books` routing index, from Claude Haiku through the headless runner (user decision
2026-12-02; replaces the Qwen GPU notebook). One call per book, about 200 tokens, generated once.

    python -m folio.retrieval.synopsis INGEST_DIR data/synopses.jsonl [--max N]

Output: one {"id": <Book.id>, "synopsis": "..."} per line, the format `folio.retrieval.routing --synopses` reads.
Resumable: ids already in the file are skipped. Stops on a rate limit (rerun later); stop it yourself at 98% of the
5-hour usage window. Books without a line fall back to title + author + subjects + opening text.
"""
from __future__ import annotations

import json
from pathlib import Path

HEAD_CHARS, TAIL_CHARS = 6000, 2000          # opening + ending carry the plot
SYSTEM = ("Write a synopsis of about 150 words (no more than 200 tokens) of the book, for a search index: name the "
          "main characters, setting, themes and what happens. Use only the excerpts and the metadata; do not invent.")
SCHEMA = {"type": "object", "properties": {"synopsis": {"type": "string"}}, "required": ["synopsis"],
          "additionalProperties": False}


def prompt(title: str, author: str | None, subjects: list[str], text: str) -> str:
    return (f"Title: {title}. Author: {author or 'unknown'}. Subjects: {'; '.join(subjects)}.\n\n"
            f"Opening:\n{text[:HEAD_CHARS]}\n\nEnding:\n{text[-TAIL_CHARS:]}")


def generate(repo, out: Path, runner, max_books: int | None = None) -> int:
    from folio.reader.claude_headless.errors import RateLimited
    done = {json.loads(ln)["id"] for ln in out.read_text().splitlines() if ln.strip()} if out.exists() else set()
    out.parent.mkdir(parents=True, exist_ok=True)
    n, off = 0, 0
    with out.open("a", encoding="utf-8") as f:
        while True:
            books, _ = repo.list(off, 200)
            if not books:
                return n
            off += len(books)
            for b in books:
                if b.id in done or b.uploaded or (max_books is not None and n >= max_books):
                    continue
                text = repo.text(b.id) or ""
                try:
                    res = runner.run_json(prompt(b.title, b.author, b.subjects, text), SYSTEM, SCHEMA)
                except RateLimited:
                    print(f"rate limited after {n} synopses; rerun later to resume")
                    return n
                f.write(json.dumps({"id": b.id, "synopsis": res.output["synopsis"].strip()}) + "\n")
                f.flush()
                n += 1


if __name__ == "__main__":
    import argparse

    from folio.ingest.deps import make_repo
    from folio.reader.claude_headless.runner import ClaudeRunner
    ap = argparse.ArgumentParser(prog="folio.retrieval.synopsis")
    ap.add_argument("ingest_dir")
    ap.add_argument("out")
    ap.add_argument("--max", type=int, default=None, help="at most N new synopses this run")
    a = ap.parse_args()
    print(generate(make_repo(a.ingest_dir), Path(a.out), ClaudeRunner(), a.max), "synopses written to", a.out)
