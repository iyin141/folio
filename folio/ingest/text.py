"""Cleaning, tokenizer approximation, chapter detection and chunking. Pure python, no models."""
from __future__ import annotations

import re
from dataclasses import dataclass

from folio.contracts import Chapter, Chunk

# Token approximation: words and single punctuation marks. BERT WordPiece (bge) splits rare words further,
# so real model tokens run ~1.2-1.3x this count; 400 of ours stays under bge's 512 limit.
TOKEN_RE = re.compile(r"\w+|[^\w\s]")
CHUNK_TOKENS, OVERLAP_TOKENS = 400, 50


def count_tokens(text: str) -> int:
    return sum(1 for _ in TOKEN_RE.finditer(text))


# ---------------------------------------------------------------- cleaning
_START = re.compile(
    r"^[ \t]*\*{3}[ \t]*START OF (?:THE|THIS) PROJECT GUTENBERG[^\n]*$"      # modern, and "***START OF ..."
    r"|^[ \t]*\*END\*[ \t]*THE SMALL PRINT[^\n]*$"                            # 1990s header
    r"|^[ \t]*\*{3}[ \t]*START\*?[^\n]*PROJECT GUTENBERG[^\n]*$", re.I | re.M)
_END = re.compile(
    r"^[ \t]*\*{3}[ \t]*END OF (?:THE|THIS) PROJECT GUTENBERG[^\n]*$"
    r"|^[ \t]*End of (?:the )?Project Gutenberg(?:'s)?[^\n]*$"
    r"|^[ \t]*\*{3}[ \t]*END[: ]*OF THE PROJECT GUTENBERG[^\n]*$", re.I | re.M)


def clean_gutenberg(raw: str) -> tuple[str, dict]:
    """Strip header/footer boilerplate. Returns (text, info). Newlines normalised to \n, BOM removed."""
    t = raw.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    s = _START.search(t)
    body_start = s.end() if s else 0
    e = None
    for e in _END.finditer(t, body_start):   # the last END marker wins (some books embed others)
        pass
    body_end = e.start() if e else len(t)
    return t[body_start:body_end].strip("\n") + "\n", {"has_start": bool(s), "has_end": bool(e)}


def header_meta(raw: str) -> dict[str, str]:
    """Title / Author from the Gutenberg header block (used when the catalog entry is a stub)."""
    head = raw[:6000]
    return {k.lower(): " ".join(v.split()) for k, v in re.findall(r"^(Title|Author):[ 	]*(.+)$", head, re.M)}


# ---------------------------------------------------------------- chapters
_ROMAN = r"[IVXLCDM]+"
_HEAD = re.compile(
    r"^[ \t]*(?:"
    rf"(?:CHAPTER|Chapter|BOOK|Book|PART|Part|VOLUME|Volume|LETTER|Letter|STAVE|Stave|ACT|Act)[ \t]+(?:{_ROMAN}|\d+|[A-Z][A-Za-z\-]+)\b[^\n]{{0,70}}"
    rf"|{_ROMAN}\.?"                       # bare roman numeral line
    r"|\d{1,3}\.?"                          # bare number line
    r"|(?:PREFACE|INTRODUCTION|PROLOGUE|EPILOGUE|CONTENTS|APPENDIX)[^\n]{0,40}"
    r")[ \t]*$", re.M)
SECTION_CHARS = 30_000     # fallback section size
MIN_HEADINGS = 3
_TOC_GAP = 250             # a heading followed by another within this many chars is a table-of-contents entry


def _line_ok(text: str, m: re.Match) -> bool:
    """A heading line sits alone: blank line (or text start) before it and after it."""
    return m.start() == 0 or text[:m.start()].endswith("\n\n")


def detect_chapters(text: str, book_id: int) -> list[Chapter]:
    cands = [m for m in _HEAD.finditer(text) if _line_ok(text, m) and not m.group().strip().upper().startswith("CONTENTS")]
    # drop table-of-contents runs: consecutive headings with almost no text between them
    heads = [m for i, m in enumerate(cands)
             if i + 1 == len(cands) or cands[i + 1].start() - m.end() > _TOC_GAP]
    if len(heads) < MIN_HEADINGS:
        return _fixed_sections(text, book_id)
    starts = [m.start() for m in heads]
    titles: list[str | None] = []
    for m in heads:
        title = m.group().strip()
        nxt = re.match(r"\n+[ \t]*([^\n]{1,60})[ \t]*\n", text[m.end():])
        if nxt and len(title) <= 20 and nxt.group(1).strip():     # bare "CHAPTER I.": add the subtitle line
            title += " - " + nxt.group(1).strip()
        titles.append(title)
    bounds = ([0] if starts[0] > 0 and text[:starts[0]].strip() else []) + starts
    names = ([None] if len(bounds) > len(starts) else []) + titles
    if len(bounds) == len(starts):
        bounds[0] = 0
    ends = bounds[1:] + [len(text)]
    return [Chapter(book_id=book_id, idx=i, title=n, start_char=a, end_char=b)
            for i, (a, b, n) in enumerate(zip(bounds, ends, names))]


def _fixed_sections(text: str, book_id: int) -> list[Chapter]:
    out, a = [], 0
    while a < len(text):
        b = min(a + SECTION_CHARS, len(text))
        if b < len(text):                       # cut at a paragraph break when one exists in the last 20%
            cut = text.rfind("\n\n", a + int(SECTION_CHARS * 0.8), b)
            b = cut + 2 if cut != -1 else b
        out.append(Chapter(book_id=book_id, idx=len(out), title=f"Section {len(out) + 1}", start_char=a, end_char=b))
        a = b
    return out or [Chapter(book_id=book_id, idx=0, title=None, start_char=0, end_char=0)]


# ---------------------------------------------------------------- chunking
def chunk_book(text: str, chapters: list[Chapter], book_id: int,
               size: int = CHUNK_TOKENS, overlap: int = OVERLAP_TOKENS) -> list[Chunk]:
    """Sliding token windows per chapter (never across one). Invariant: chunk.text == text[start_char:end_char]."""
    step = size - overlap
    out: list[Chunk] = []
    for ch in chapters:
        spans = [(ch.start_char + m.start(), ch.start_char + m.end())
                 for m in TOKEN_RE.finditer(text[ch.start_char:ch.end_char])]
        i = 0
        while i < len(spans):
            j = min(i + size, len(spans))
            a, b = spans[i][0], spans[j - 1][1]
            out.append(Chunk(book_id=book_id, chapter_idx=ch.idx, chunk_idx=len(out),
                             start_char=a, end_char=b, text=text[a:b]))
            if j == len(spans):
                break
            i += step
    return out


@dataclass
class Prepared:
    text: str
    chapters: list[Chapter]
    chunks: list[Chunk]
    n_tokens: int


def prepare(raw: str, book_id: int) -> Prepared:
    text, _ = clean_gutenberg(raw)
    chapters = detect_chapters(text, book_id)
    return Prepared(text, chapters, chunk_book(text, chapters, book_id), count_tokens(text))
