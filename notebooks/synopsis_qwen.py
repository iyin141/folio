"""DEFERRED-VM / GPU notebook outline (Kaggle or Colab T4): ~200-token synopses with Qwen2.5-3B-Instruct. NEVER Claude.
Run in the same notebook session as the embedding run. Cells are `# %%` blocks (jupytext percent format).

Output: synopses.jsonl, one {"id": <Book.id = Gutenberg id>, "synopsis": "..."} per line. Feed it to
`python -m folio.retrieval.routing INGEST_DIR --synopses synopses.jsonl`. Books without a line fall back to
title + author + subjects + opening text. Resumable: ids already in the file are skipped.
"""
# %% install
# !pip -q install "transformers>=4.45" accelerate

# %% load model
import json
from pathlib import Path

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

MODEL = "Qwen/Qwen2.5-3B-Instruct"
tok = AutoTokenizer.from_pretrained(MODEL, padding_side="left")
model = AutoModelForCausalLM.from_pretrained(MODEL, torch_dtype=torch.float16, device_map="auto")

# %% inputs: INGEST/meta/<id>.json (BookRecord) and INGEST/text/<id>.txt from the ingest run
INGEST = Path("/kaggle/input/folio-ingest")          # adjust
OUT = Path("synopses.jsonl")
done = {json.loads(ln)["id"] for ln in OUT.read_text().splitlines()} if OUT.exists() else set()
HEAD_CHARS, TAIL_CHARS = 6000, 2000                  # opening + ending give the model plot-bearing text

PROMPT = ("Write a synopsis of about 150 words (no more than 200 tokens) of the book below, for a search index: "
          "name the main characters, setting, themes and what happens. Use only the excerpts and the metadata; "
          "do not invent. Title: {title}. Author: {author}. Subjects: {subjects}.\n\nOpening:\n{head}\n\nEnding:\n{tail}")


def prompt(meta, text):
    b = meta["book"]
    msg = PROMPT.format(title=b["title"], author=b.get("author") or "unknown", subjects="; ".join(b["subjects"]),
                        head=text[:HEAD_CHARS], tail=text[-TAIL_CHARS:])
    return tok.apply_chat_template([{"role": "user", "content": msg}], tokenize=False, add_generation_prompt=True)


# %% generate (batch of 8, greedy, 220 new tokens), append to the JSONL as we go
ids = sorted(int(p.stem) for p in (INGEST / "meta").glob("*.json") if int(p.stem) not in done)
for i in range(0, len(ids), 8):
    part = ids[i:i + 8]
    metas = [json.loads((INGEST / "meta" / f"{b}.json").read_text()) for b in part]
    texts = [(INGEST / "text" / f"{b}.txt").read_text() for b in part]
    enc = tok([prompt(m, t) for m, t in zip(metas, texts)], return_tensors="pt", padding=True).to(model.device)
    out = model.generate(**enc, max_new_tokens=220, do_sample=False)
    with OUT.open("a") as f:
        for b, o in zip(part, out):
            f.write(json.dumps({"id": b, "synopsis": tok.decode(o[enc.input_ids.shape[1]:], skip_special_tokens=True).strip()}) + "\n")
