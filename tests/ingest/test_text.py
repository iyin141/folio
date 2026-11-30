import pytest

from folio.ingest.text import CHUNK_TOKENS, OVERLAP_TOKENS, TOKEN_RE, clean_gutenberg, count_tokens, detect_chapters, prepare


@pytest.mark.parametrize("name", ["modern", "old_crlf", "parts"])
def test_clean_strips_boilerplate(fx, name):
    t, info = clean_gutenberg(fx(name))
    assert info == {"has_start": True, "has_end": True}
    for junk in ("Project Gutenberg", "License text", "footer junk", "\r", "\ufeff", "small print"):
        assert junk.lower() not in t.lower() or junk == "Project Gutenberg" and False
    assert "whales" in t


def test_clean_no_markers_keeps_everything(fx):
    raw = fx("plain")
    t, info = clean_gutenberg(raw)
    assert info == {"has_start": False, "has_end": False} and t.strip() == raw.strip()


def test_chapters_modern_skips_toc(fx):
    t, _ = clean_gutenberg(fx("modern"))
    ch = detect_chapters(t, 1)
    heads = [c.title for c in ch]
    assert len([h for h in heads if h and h.startswith("CHAPTER")]) == 4        # TOC entries dropped
    assert "The Chapter 0" in ch[1].title or "The Chapter 0" in " ".join(h for h in heads if h)
    assert ch[0].start_char == 0 and ch[-1].end_char == len(t)
    assert all(a.end_char == b.start_char for a, b in zip(ch, ch[1:]))           # contiguous


def test_chapters_roman_and_parts(fx):
    for name, n in (("old_crlf", 4), ("parts", 3)):
        t, _ = clean_gutenberg(fx(name))
        assert len([c for c in detect_chapters(t, 1) if c.title]) == n, name


def test_fixed_section_fallback(fx):
    t, _ = clean_gutenberg(fx("plain"))
    ch = detect_chapters(t, 1)
    assert len(ch) > 3 and ch[0].title == "Section 1" and ch[-1].end_char == len(t)


@pytest.mark.parametrize("name", ["modern", "old_crlf", "plain", "parts"])
def test_chunk_invariants(fx, name):
    p = prepare(fx(name), 7)
    assert p.chunks
    by_ch = {c.idx: c for c in p.chapters}
    for i, c in enumerate(p.chunks):
        assert c.text == p.text[c.start_char:c.end_char]                          # exact offsets
        assert c.chunk_idx == i and c.book_id == 7
        ch = by_ch[c.chapter_idx]
        assert ch.start_char <= c.start_char and c.end_char <= ch.end_char        # never crosses a chapter
        assert count_tokens(c.text) <= CHUNK_TOKENS


def test_chunk_overlap_and_size():
    text = " ".join(f"w{i}" for i in range(1000)) + "\n"
    from folio.contracts import Chapter
    ch = [Chapter(book_id=1, idx=0, title=None, start_char=0, end_char=len(text))]
    from folio.ingest.text import chunk_book
    cs = chunk_book(text, ch, 1)
    assert [count_tokens(c.text) for c in cs][:2] == [400, 400]
    a, b = cs[0], cs[1]
    shared = [m.group() for m in TOKEN_RE.finditer(a.text)][-OVERLAP_TOKENS:]
    assert shared == [m.group() for m in TOKEN_RE.finditer(b.text)][:OVERLAP_TOKENS]
    assert count_tokens(cs[-1].text) > OVERLAP_TOKENS                             # no tiny tail chunk
    assert cs[-1].end_char == text.rstrip().__len__()


def test_header_meta(fx):
    from folio.ingest.text import header_meta
    assert header_meta(fx("modern")) == {"title": "Test Whales", "author": "A. Writer"}
    assert header_meta(fx("plain")) == {}
